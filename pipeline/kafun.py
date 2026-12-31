"""Japan: cedar and cypress pollen as counted, never a forecast.

Three things, all grains/cm2 a day by the Durham method:

- kafun_jp.json, made by tools/make_kafun.py from the open files of the Ministry of the Environment (28 points in 2026,
  Public Data License 1.0) and of Osaka Prefecture (3 health centres, CC BY 4.0): when the season began and ended at each
  point in 2024-2026, the mean count of each week from January 1, and the ministry's autumn survey of cedar buds (percent
  of the ten-year mean, one figure a prefecture).
- Osaka's own table of this year, which the prefecture updates every day from February 1 to May 31.
- the ministry's table of this year, a PDF its page links to while the season runs.

The class limits are the ones the Japanese Society of Palynology set in December 2023 and the ministry asks everybody to
use: under 10 few, 10 a little, 30 many, 50 very many, 100 extremely many. Pollen is not weather in the sense of the
Meteorological Service Act (the JMA's own answer), and nothing here looks ahead: the app counts the days to the usual
start and shows what was counted."""
import datetime as dt
import io
import json
import re
from pathlib import Path

from .common import clean, get_json, haversine_km, iso, parse_iso
from .jma import PREF

DATA = Path(__file__).with_name("kafun_jp.json")
STORE = Path("cache/kafun.json")
PAGE = "https://www.env.go.jp/chemi/anzen/kafun/"
OSAKA = "https://data.bodik.jp/api/3/action/package_show?id=270008_kafun_{year}"
OSAKA_AT = {"茨木": "茨木市", "藤井寺": "藤井寺市", "泉佐野": "泉佐野市"}
LIMITS = [10, 30, 50, 100]
FAR_KM = 100.0     # a counting point farther than this says nothing about a town
FRESH_DAYS = 4     # weekend counts come on Monday or Tuesday
ASK_H = 2.5
MONTHS = (1, 2, 3, 4, 5, 6)
ATTR = ("花粉：環境省「花粉情報サイト」（https://www.env.go.jp/chemi/anzen/kafun/）、大阪府「大阪府保健所の花粉情報」（CC BY 4.0、"
        "https://data.bodik.jp/organization/270008）を加工して作成。測定値をまとめたもので、予報ではありません。")
_data = None


def data():
    global _data
    if _data is None:
        _data = json.loads(DATA.read_text(encoding="utf-8"))
    return _data


def tokyo(now):
    return (now + dt.timedelta(hours=9)).date()


def number(s):
    try:
        v = float(str(s).replace(",", "").strip())
    except ValueError:
        return None
    return v if 0 <= v < 20000 else None


def osaka_last(text):
    """(date, cedar + cypress) of the last day with a count in one of the prefecture's tables."""
    best = None
    for line in text.splitlines()[1:]:
        c = [x.strip() for x in line.split(",")]
        m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", c[0]) if c else None
        if not m or len(c) < 4 or number(c[2]) is None:
            continue
        d = dt.date(int(m[1]), int(m[2]), int(m[3]))
        if best is None or d > best[0]:
            best = (d, number(c[2]) + (number(c[3]) or 0.0))
    return best


def osaka(now, fetch=get_json, raw=None):
    """{"茨木市": ["2027-02-20", 35.0], ...}"""
    out = {}
    j = fetch(OSAKA.format(year=tokyo(now).year))
    for r in (j.get("result") or {}).get("resources") or []:
        at = next((v for k, v in OSAKA_AT.items() if k in (r.get("name") or "")), None)
        if not at or not (r.get("url") or "").startswith("https://data.bodik.jp/"):
            continue
        b = raw(r["url"])
        try:
            t = b.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = b.decode("cp932", "replace")
        last = osaka_last(t)
        if last:
            out[at] = [last[0].isoformat(), round(last[1], 1)]
    return out


def ministry_link(html):
    """The table of cedar and cypress together that the ministry's page points to."""
    for href, text in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', html, re.S | re.I):
        if "合計" in re.sub(r"<[^>]+>", "", text):
            return href if href.startswith("http") else "https://www.env.go.jp" + href
    return None


def ministry_table(pdf, year):
    """The last counted day of each point in the ministry's PDF, when it is this year's."""
    import pdfplumber
    page = pdfplumber.open(io.BytesIO(pdf)).pages[0]
    ws = page.extract_words(x_tolerance=1.2, y_tolerance=2)
    if not any(w["text"].startswith(f"{year}年") for w in ws):
        return {}
    head = next(w for w in ws if w["text"] == "地点名")
    cols = [(w["text"].strip("*"), (w["x0"] + w["x1"]) / 2) for w in ws if abs(w["top"] - head["top"]) < 4 and w["text"] != "地点名"]
    gap = min(b[1] - a[1] for a, b in zip(cols, cols[1:])) / 2
    out = {}
    for a in (w for w in ws if re.fullmatch(r"\d+/\d+", w["text"]) and w["x0"] < head["x1"] + 40):
        m, d = map(int, a["text"].split("/"))
        for w in ws:
            v = number(w["text"]) if abs(w["top"] - a["top"]) < 3 and w["x0"] > a["x1"] + 20 else None
            if v is None:
                continue
            mid = (w["x0"] + w["x1"]) / 2
            c = min(cols, key=lambda c: abs(c[1] - mid))
            if abs(c[1] - mid) < gap:
                day = dt.date(year, m, d).isoformat()
                if c[0] not in out or day > out[c[0]][0]:
                    out[c[0]] = [day, round(v, 1)]
    return out


def counts(now, log=print, fetch=get_json, raw=None, page=None, store=None):
    """This year's last counts, asked for every few hours from January to June."""
    if tokyo(now).month not in MONTHS:
        return {}
    store = store or STORE
    try:
        kept = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    if kept.get("year") != tokyo(now).year:
        kept = {"year": tokyo(now).year, "last": {}}
    if kept.get("t") and (now - parse_iso(kept["t"])).total_seconds() < ASK_H * 3600:
        return kept["last"]
    if raw is None or page is None:
        import requests

        def raw(u):
            r = requests.get(u, timeout=40, headers={"User-Agent": "honest-air-data (ditaillabs@gmail.com)"})
            r.raise_for_status()
            return r.content

        def page(u):
            return raw(u).decode("utf-8", "replace")
    got, said = {}, []
    try:
        link = ministry_link(page(PAGE))
        if link and link != kept.get("pdf_old"):
            t = ministry_table(raw(link), tokyo(now).year)
            got.update(t)
            said.append(f"ministry {len(t)}")
            if not t:
                kept["pdf_old"] = link  # last year's table: not read again until the link changes
    except Exception as e:  # noqa: BLE001
        said.append(f"ministry: {clean(e)[:90]}")
    try:
        t = osaka(now, fetch, raw)
        got.update(t)  # daily, so it wins over the ministry's Izumisano
        said.append(f"osaka {len(t)}")
    except Exception as e:  # noqa: BLE001
        said.append(f"osaka: {clean(e)[:90]}")
    for k, v in got.items():
        if k not in kept["last"] or v[0] >= kept["last"][k][0]:
            kept["last"][k] = v
    kept["t"] = iso(now)
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps(kept, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log("kafun: " + ", ".join(said))
    return kept["last"]


def prefecture(p, points):
    """Two digits of the prefecture: the place's own, else the office of the nearest JMA point."""
    if p.get("id") in PREF:
        return PREF[p["id"]]
    if not points:
        return None
    return min((haversine_km(p["lat"], p["lon"], q[3], q[4]), q[0]) for q in points)[1][:2]


def block(p, now, points=(), last=None):
    """What a Japanese place carries as "polcal", or None far from every counting point."""
    d = data()
    near = sorted((haversine_km(p["lat"], p["lon"], s["lat"], s["lon"]), n) for n, s in d["st"].items())
    km, at = near[0]
    if km > FAR_KM:
        return None
    s = d["st"][at]
    out = {"at": at, "en": s["en"], "ko": s["ko"], "km": round(km), "y": s["y"], "st": s["st"], "wk": s["wk"], "hi": s["hi"], "d30": s["d30"], "lim": LIMITS}
    pref = d["bud"]["p"].get(prefecture(p, points) or "")
    if pref and pref[2] > 1:  # Okinawa is set against one year only
        out["bud"] = {"a": pref[0], "en": pref[3], "ko": pref[4], "p": pref[1], "yr": pref[2], "d": d["bud"]["on"]}
    here = tokyo(now)
    for km2, n in near:
        c = (last or {}).get(n)
        if km2 > FAR_KM:
            break
        if c and 0 <= (here - dt.date.fromisoformat(c[0])).days <= FRESH_DAYS:
            out["now"] = {"at": n, "en": d["st"][n]["en"], "ko": d["st"][n]["ko"], "km": round(km2), "d": c[0], "n": c[1]}
            break
    return out
