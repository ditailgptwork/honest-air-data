"""Radiation around nuclear power plants: KHNP's real-time ambient dose (data.go.kr 15157701, licence: no restriction)
for the cities within 30 km of a plant (today Busan and Ulsan).

The portal's Swagger (read 2026-12-04) documents GET /getradiorate with serviceKey and genName (KR 고리 / SU 새울 /
WS 월성 / YK 한빛 / UJ 한울) and an answer of header{resultCode, resultMsg} and body{items{item{expl, name, time,
value}}, numOfRows, pageNo, totalCount}, where value is the dose in uSv/h and time the time of the reading. Those
fields are read by name. If the answer comes in another shape, it is read generically as before: every <item> becomes
a dict, and the dose is the one field that is a number in every item and sits where ambient gamma sits (0.01-5 uSv/h,
or 10-5000 nSv/h, converted). If the dose cannot be decided, nothing is shown for the city; the first items still go
to v1/radiation.json, so a real answer can be checked.

The app gets the median of the posts, their number and time, and, once three days are in our own record, this area's
own range over the last seven days (no national threshold is quoted, no alarm word, no forecast). The record (hourly
medians per plant, 14 days) is carried forward through the published site with a copy in the Actions cache.
"""
import datetime as dt
import json
import os
import re
import statistics
import xml.etree.ElementTree as ET
from pathlib import Path

from .common import clean, get_json, get_text, haversine_km, iso

BASE = "https://apis.data.go.kr/B552041/radiorate"
PATHS = ("/getradiorate", "", "/getRadiorate", "/getRadioRate")  # documented first (Swagger 2026-12-04); what answers is kept
PAGE = {"numOfRows": "100", "pageNo": "1"}  # the answer pages (numOfRows, pageNo); asked once with paging, once without
URL = os.environ.get("RADBOOK_URL", "https://ditailgptwork.github.io/honest-air-data/v1/radbook.json")
VERSION = 1
KEEP_D = 14
RANGE_D = 7
MIN_DAYS = 3
MAX_KM = 30.0
PLANTS = {  # code: (Korean name, English name, lat, lon)
    "KR": ("고리", "Kori", 35.3197, 129.2896),
    "SU": ("새울", "Saeul", 35.3330, 129.3010),
    "WS": ("월성", "Wolsong", 35.7128, 129.4750),
    "YK": ("한빛", "Hanbit", 35.4150, 126.4237),
    "UJ": ("한울", "Hanul", 37.0929, 129.3832),
}
DOSE_WORDS = ("dose", "rate", "val", "nsv", "usv", "sv", "radi", "data")  # 'expl' is a description (Swagger)
TIME_RE = re.compile(r"\d{4}[-./]?\d{2}[-./]?\d{2}[ T]?\d{0,2}:?\d{0,2}")


def nearest(city):
    """(code, km) of the nearest plant within MAX_KM of a Korean city, else None."""
    if city.get("cc") != "KR":
        return None
    best = min(((k, haversine_km(city["lat"], city["lon"], p[2], p[3])) for k, p in PLANTS.items()), key=lambda x: x[1])
    return best if best[1] <= MAX_KM else None


def load(url=URL, fallback=Path("cache/radbook.json")):
    """(book, source) as in ledger.load: 'site', 'new', 'cache' or 'lost'."""
    try:
        j = get_json(url, {"t": int(dt.datetime.now(dt.timezone.utc).timestamp())}, tries=3, pause=2.0)
        if isinstance(j, dict) and j.get("v") == VERSION:
            return j.get("plants", {}), "site"
        return {}, "new"
    except Exception as e:  # noqa: BLE001
        if "HTTP 404" in str(e):
            return {}, "new"
    try:
        j = json.loads(Path(fallback).read_text(encoding="utf-8"))
        if isinstance(j, dict) and j.get("v") == VERSION:
            return j.get("plants", {}), "cache"
    except Exception:  # noqa: BLE001
        pass
    return {}, "lost"


def items(text):
    """Every <item> of the answer as {tag: text}; raises on a gateway or service error."""
    root = ET.fromstring(text.strip())
    reason = (root.findtext(".//returnReasonCode") or "").strip()
    if reason and reason != "00":
        raise RuntimeError("gateway %s %s" % (reason, (root.findtext(".//returnAuthMsg") or "").strip()))
    code = (root.findtext(".//resultCode") or "").strip()
    if code and code not in ("00", "0", "0000", "INFO-000", "200"):
        raise RuntimeError("KHNP %s %s" % (code, (root.findtext(".//resultMsg") or "").strip()))
    return [{c.tag: (c.text or "").strip() for c in el} for el in root.iter() if el.tag.lower() == "item" and len(el)]


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _num_loose(v):
    """The first number in a field that may carry its unit ("0.105 uSv/h")."""
    m = re.search(r"-?\d+(?:\.\d+)?", str(v or "").replace(",", ""))
    return float(m.group()) if m else None


def _unit(med):
    return "uSv/h" if 0.01 <= med <= 5 else ("nSv/h" if 10 <= med <= 5000 else None)


def detect(rows):
    """{"dose", "unit" ("uSv/h" | "nSv/h"), "name", "time"} or None when the dose field is not clear."""
    if not rows:
        return None
    keys = sorted(set().union(*rows))
    if "value" in keys:  # the documented answer: value = uSv/h (a number in nSv/h range is converted, not trusted)
        vals = [v for v in (_num_loose(r.get("value")) for r in rows) if v is not None]
        unit = _unit(statistics.median(vals)) if vals and len(vals) * 2 >= len(rows) else None
        if unit:
            return {"dose": "value", "unit": unit, "name": "name" if "name" in keys else ("expl" if "expl" in keys else None),
                    "time": "time" if "time" in keys else None}
    nums = {}
    for k in keys:
        vals = [_num(r.get(k)) for r in rows]
        if all(v is not None for v in vals):
            nums[k] = vals

    def unit_of(k, vals):
        med = statistics.median(vals)
        kl = k.lower()
        if "nsv" in kl or (10 <= med <= 5000 and "usv" not in kl):
            return "nSv/h" if 10 <= med <= 5000 else None
        return "uSv/h" if 0.01 <= med <= 5 else None

    plaus = {k: unit_of(k, v) for k, v in nums.items()}
    plaus = {k: u for k, u in plaus.items() if u and not all(33 <= x <= 39 or 124 <= x <= 132 for x in nums[k])}
    named = [k for k in plaus if any(w in k.lower() for w in DOSE_WORDS)]
    decimals = [k for k in plaus if plaus[k] == "uSv/h" and any(x != int(x) for x in nums[k])]
    pick = named[0] if len(named) == 1 else (decimals[0] if len(decimals) == 1 and not named else None)
    if pick is None:
        return None
    texts = [k for k in keys if k not in nums and len({r.get(k) for r in rows}) > 1]
    times = [k for k in keys if all(TIME_RE.search(r.get(k) or "") for r in rows)]
    name = next((k for k in texts if k not in times), None)
    return {"dose": pick, "unit": plaus[pick], "name": name, "time": times[0] if times else None}


def _when(s, now):
    m = re.search(r"(\d{4})[-./]?(\d{2})[-./]?(\d{2})[ T]?(\d{2})?:?(\d{2})?", s or "")
    if not m:
        return now
    y, mo, d, h, mi = (int(x) if x else 0 for x in m.groups())
    try:
        return dt.datetime(y, mo, d, h, mi, tzinfo=dt.timezone(dt.timedelta(hours=9))).astimezone(dt.timezone.utc)
    except ValueError:
        return now


def summary(rows, f, now):
    """The plant area now: median of the posts in uSv/h, their number, the latest time."""
    vals = [_num_loose(r.get(f["dose"])) for r in rows]
    vals = [v / 1000.0 if f["unit"] == "nSv/h" else v for v in vals if v is not None]
    if not vals:
        return None
    at = max((_when(r.get(f["time"]), now) for r in rows), default=now) if f.get("time") else now
    return {"usv": round(statistics.median(vals), 3), "posts": len(vals), "at": iso(min(at, now))}


def fetch(key, code, book_meta):
    """The answer's items for one plant: the documented path with paging first; remembers what answered."""
    if book_meta.get("path") is not None:
        combos = [(book_meta["path"], bool(book_meta.get("paged", False)))]
    else:
        combos = [(p, pg) for p in PATHS for pg in (True, False)]
    last = None
    for p, pg in combos:
        try:
            params = {"serviceKey": key, "genName": code, **(PAGE if pg else {})}
            rows = items(get_text(BASE + p, params, timeout=(6, 20)))
            book_meta["path"], book_meta["paged"] = p, pg
            return rows
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(clean(last))


def refresh(book, key, cities, now, fetcher=None):
    """Read the plants that have a city within 30 km. Returns ({code: now-summary}, raw for radiation.json, note)."""
    need = sorted({n[0] for n in (nearest(c) for c in cities) if n})
    meta = book.setdefault("_meta", {})
    got, raw, notes = {}, {}, []
    for code in need:
        try:
            rows = (fetcher or (lambda k, c: fetch(k, c, meta)))(key, code)
            f = detect(rows)
            raw[code] = {"n": len(rows), "fields": f, "sample": rows[:6]}
            if not f:
                notes.append(f"{code} {len(rows)} items, dose field unclear")
                continue
            s = summary(rows, f, now)
            if s:
                got[code] = s
                hist = book.setdefault(code, {})
                hist[now.strftime("%Y-%m-%dT%H")] = s["usv"]
                notes.append(f"{code} {s['posts']} posts {s['usv']} uSv/h ({f['dose']}, {f['unit']})")
        except Exception as e:  # noqa: BLE001
            raw[code] = {"error": clean(e)[:200]}
            notes.append(f"{code} {clean(e)[:100]}")
    return got, raw, "radiation: " + ("; ".join(notes) if notes else "no plant within 30 km")


def for_city(city, got, book, now):
    """What the app shows for a city within 30 km of a plant, or None."""
    n = nearest(city)
    if not n or n[0] not in got:
        return None
    code, km = n
    p = PLANTS[code]
    out = {"plant": p[0], "plant_en": p[1], "km": round(km, 1), **got[code]}
    hist = book.get(code) or {}
    cut = (now - dt.timedelta(days=RANGE_D)).strftime("%Y-%m-%dT%H")
    recent = {k: v for k, v in hist.items() if k >= cut}
    if len({k[:10] for k in recent}) >= MIN_DAYS:
        out["lo"], out["hi"] = round(min(recent.values()), 3), round(max(recent.values()), 3)
    return out


def prune(book, now):
    cut = (now - dt.timedelta(days=KEEP_D)).strftime("%Y-%m-%dT%H")
    for code in [c for c in book if c != "_meta"]:
        book[code] = {k: v for k, v in book[code].items() if k >= cut}
        if not book[code]:
            del book[code]
    return book


def payload(book, now):
    return {"v": VERSION, "generated": iso(now), "keep_d": KEEP_D, "plants": book}


def stats(book, source, got):
    return {"from": source, "plants_now": sorted(got), "hours": sum(len(v) for k, v in book.items() if k != "_meta")}
