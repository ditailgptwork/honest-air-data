"""Japan: the forecasts of the Japan Meteorological Agency as issued, and what its nearest gauges measure now.

    wx.hours  rain or snow, from the area forecast for every three hours (地域時系列予報, 142 areas, issued at 5, 11 and 17 h);
              one character an hour as in the other countries, and "step": 3 because the JMA says it of three hours at a time
    wx.h3     the same forecast as printed: the weather of each three hours (0 fine, 1 cloudy, 2 rain, 3 rain or snow, 4 snow)
              and the temperature at the start of each, at the point the JMA gives it for ("pt")
    wx.pop6   its chance of rain for each six hours, as printed
    wx.days   today and the next two days (府県天気予報): weather, largest chance of rain, lowest and highest temperature
    wx.wmo    now: rain or snow when a gauge within reach measures it, else the sky of the forecast

2027-01-01: a place in Japan had the day's weather code and the largest chance of rain of the next 24 hours, nothing by the
hour. "Cloudy, rain at night" was then a good day for the washing, "rain" was rain from midnight to midnight, and from
midnight to the issue of 5 h the code was that of the day before.

Passing on the JMA's own forecast needs no permit under the Meteorological Service Act when it is not changed and is named as
the JMA's (https://www.jma.go.jp/jma/kishou/minkan/q_a_m.html); no value is worked out for a time or place the JMA does not give."""
import datetime as dt
import json
import math
import time
from pathlib import Path

from .common import clean, get_json, get_text, haversine_km, iso, parse_iso, r1, vmax, vmin, wmo_from_jma

JMA = "https://www.jma.go.jp/bosai"
STORE = Path("cache") / "v2_jma.json"
# the JMA writes two of its areas into the neighbouring office's file
FILE = {"014030": "014100", "460040": "460100"}
JST = dt.timezone(dt.timedelta(hours=9))
WET = {"雨": "1", "雨または雪": "1", "雪": "2"}
SKY = {"晴れ": "0", "くもり": "1", "雨": "2", "雨または雪": "3", "雪": "4"}
# the weather codes of a day: the JMA's own table (TELOPS of https://www.jma.go.jp/bosai/forecast/) files these under snow
SNOWY = {104, 105, 115, 116, 117, 160, 170, 181, 204, 205, 215, 216, 217, 228, 229, 230, 250, 260, 270, 281, 303, 309, 314, 315, 322,
         326, 327, 340, 361, 371}
GAUGE_KM = 20.0
# the prefecture of every Japanese place (two digits, JIS X 0401): a town on a border gets its own prefecture's forecast and
# not that of a nearer city across it
PREF = json.loads((Path(__file__).with_name("jp_pref.json")).read_text(encoding="utf-8"))
H = dt.timedelta(hours=1)


def feels(t, e, ws):
    """The apparent temperature of common.py at another hour of the day: the water in the air ([e], hPa) stays, its
    percentage does not."""
    if t is None:
        return None
    top = 6.105 * math.exp(17.27 * t / (237.7 + t))
    return round(t + 0.33 * min(e if e is not None else top / 2, top) - 0.70 * (ws or 0.0) - 4.00, 1)


def with_points(now, store=None, fetch=get_json):
    """What is kept from the runs before, with every point the JMA gives a temperature forecast for: office, area, AMeDAS
    station, where it is. The points are asked for once a month."""
    try:
        kept = json.loads(Path(store or STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    if kept.get("points") and (now - parse_iso(kept["t"])).days < 30:
        return kept
    areas = fetch(f"{JMA}/forecast/const/forecast_area.json")
    table = fetch(f"{JMA}/amedas/const/amedastable.json")
    at = {k: (v["lat"][0] + v["lat"][1] / 60, v["lon"][0] + v["lon"][1] / 60) for k, v in table.items()}
    kept.update(t=iso(now),
                points=[[office, a["class10"], code, round(at[code][0], 3), round(at[code][1], 3)]
                        for office, rows in areas.items() for a in rows for code in a.get("amedas") or [] if code in at],
                amedas=[[k, round(v[0], 3), round(v[1], 3), table[k].get("elems", "")] for k, v in at.items()])
    return kept


def day_code(c):
    """A day's weather code of the JMA as a WMO one: the sky it begins with, snow where its table says snow, thunder and fog by name."""
    n = int(c)
    if n in (140, 240, 350):
        return 95
    if n >= 400 or n in SNOWY:
        return 71 if n < 300 else 73
    return 45 if n == 209 else wmo_from_jma(c)


def thunder(text):
    """Thunder over the area; "所により 雷を伴う" is thunder here and there and says nothing of this place."""
    return "雷" in (text or "") and "所により" not in text.split("雷")[0]


class Japan:
    """One run's answers. [fetch] and [text] are replaced in the tests; the store keeps the points for a month, the
    three-hourly forecasts until a newer issue, and the temperatures of the days ahead until they have passed."""

    def __init__(self, now, fetch=get_json, text=get_text, store=None, pause=0.15):
        self.now, self.fetch, self.pause, self.store = now, fetch, pause, Path(store or STORE)
        self.offices, self.asked, self.failed = {}, 0, []
        self.kept = with_points(now, self.store, fetch)
        self.latest = parse_iso(text(f"{JMA}/amedas/data/latest_time.txt").strip())
        self.obs = fetch(f"{JMA}/amedas/data/map/{self.latest.strftime('%Y%m%d%H%M00')}.json")

    def save(self):
        today = self.now.astimezone(JST).date().isoformat()
        for days in (self.kept.get("temps") or {}).values():
            for d in [d for d in days if d < today]:
                del days[d]
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_text(json.dumps(self.kept, ensure_ascii=False), encoding="utf-8")

    # ------------------------------------------------------------ what was issued
    def office(self, code):
        if code not in self.offices:
            self.offices[code] = self.fetch(f"{JMA}/forecast/data/forecast/{FILE.get(code, code)}.json")
            time.sleep(self.pause)
        return self.offices[code]

    def blocks(self, area, issued):
        """The three-hourly forecast of an area by Japan's clock: {"w": {"2027-01-01T15": "雨", ...}, "t": {the same: 14}, "pt": names}.
        Asked for again only when the office has issued a newer one; the hours before the first of a new issue stay as the
        last one had them."""
        keep = self.kept.setdefault("areas", {}).setdefault(area, {"rep": "", "w": {}})
        keep.setdefault("t", {})
        if keep["rep"] != issued or "pt" not in keep:
            try:
                j = self.fetch(f"{JMA}/jmatile/data/wdist/VPFD/{area}.json")
                a = j["areaTimeSeries"]
                got = {parse_iso(t["dateTime"]).astimezone(JST).strftime("%Y-%m-%dT%H"): w
                       for t, w in zip(a["timeDefines"], a["weather"]) if t.get("duration") == "PT3H" and w}
                b = j.get("pointTimeSeries") or {}
                deg = {parse_iso(t["dateTime"]).astimezone(JST).strftime("%Y-%m-%dT%H"): x
                       for t, x in zip(b.get("timeDefines") or [], b.get("temperature") or []) if isinstance(x, (int, float))}
                if got:
                    first = min(got)
                    keep["w"] = {**{k: v for k, v in keep["w"].items() if k < first}, **got}
                    keep["t"] = {**{k: v for k, v in keep["t"].items() if k < first}, **deg}
                    keep["pt"] = [b.get("pointNameJP") or "", b.get("pointNameEN") or ""]
                    keep["rep"] = j["reportDateTime"]
                self.asked += 1
                time.sleep(self.pause)
            except Exception as e:  # noqa: BLE001  the day's forecast stands without it
                self.failed.append(f"{area}: {clean(e)[:60]}")
        old = (self.now.astimezone(JST) - 4 * H).strftime("%Y-%m-%dT%H")
        for part in ("w", "t"):
            keep[part] = {k: v for k, v in keep[part].items() if k > old}
        return keep

    def three(self, keep):
        """The next 24 hours three by three, from the three we are in, as printed."""
        k = self.now.astimezone(JST).replace(minute=0, second=0, microsecond=0)
        t0 = k.replace(hour=k.hour - k.hour % 3)
        if t0.strftime("%Y-%m-%dT%H") not in keep["w"]:
            t0 += 3 * H
        ks = [(t0 + 3 * i * H).strftime("%Y-%m-%dT%H") for i in range(9)]
        n = next((i for i, x in enumerate(ks) if keep["w"].get(x) not in SKY), 9)
        if n < 2:
            return None
        return {"t0": iso(t0), "w": "".join(SKY[keep["w"][x]] for x in ks[:n]), "t": [keep["t"].get(x) for x in ks[:n]], "pt": keep.get("pt") or ["", ""]}

    def word(self, w, t):
        k = t.astimezone(JST)
        return w.get(k.replace(hour=k.hour - k.hour % 3).strftime("%Y-%m-%dT%H"))

    def hours(self, w):
        """The next 24 hours from the hour we are in (or from the first the JMA has); stops at a missing one."""
        t0, p = self.now.replace(minute=0, second=0, microsecond=0), ""
        while not p and t0 < self.now + 3 * H and self.word(w, t0) is None:
            t0 += H
        for i in range(24):
            x = self.word(w, t0 + i * H)
            if x is None:
                break
            p += WET.get(x, "0")
        return {"t0": iso(t0), "p": p, "step": 3} if len(p) >= 3 else None

    def temps(self, code, f):
        """{date: [lowest, highest]} of a point. The issues of 5 and 11 h give today's highest twice (its lowest is past)."""
        mine = self.kept.setdefault("temps", {}).setdefault(code, {})
        ts, said = f[0]["timeSeries"][2], f[0]["reportDatetime"][:10] if f[0].get("reportDatetime") else ""
        for a in ts["areas"]:
            if a["area"]["code"] != code:
                continue
            for t, x in zip(ts.get("timeDefines") or [], a.get("temps") or []):
                h = int(t[11:13])
                if x in ("", None) or (h == 0 and t[:10] == said) or h not in (0, 9):
                    continue
                mine.setdefault(t[:10], [None, None])[0 if h == 0 else 1] = float(x)
        return mine

    def week(self, f, code):
        """{date: [weather code, chance of rain, lowest, highest]} of the seven-day forecast for the area of a point."""
        if len(f) < 2:
            return {}
        a, b = f[1]["timeSeries"][:2]
        at = {k[0]: k[1:3] for k in self.kept["amedas"]}
        here = at.get(code)
        i = 0
        if here:
            far = [haversine_km(*here, *at[x["area"]["code"]]) if x["area"]["code"] in at else 9e9 for x in b["areas"]]
            i = far.index(min(far)) if far else 0
        if i >= len(a["areas"]):
            i = 0
        num = lambda v, n: float(v[n]) if n < len(v or []) and v[n] not in ("", None) else None  # noqa: E731
        A, B = a["areas"][i], b["areas"][i] if i < len(b["areas"]) else {}
        return {t[:10]: [(A.get("weatherCodes") or [None] * 9)[n], num(A.get("pops"), n), num(B.get("tempsMin"), n), num(B.get("tempsMax"), n)]
                for n, t in enumerate(a["timeDefines"])}

    # ------------------------------------------------------------ one place
    def at(self, lat, lon, pref=None):
        first = lambda c, k: ((self.obs.get(c) or {}).get(k) or [None])[0]  # noqa: E731
        own = [q for q in self.kept["points"] if q[0][:2] == pref] or self.kept["points"]
        _, office, area, code = min((haversine_km(lat, lon, q[3], q[4]), q[0], q[1], q[2]) for q in own)
        f = self.office(office)
        ts = f[0]["timeSeries"]
        mine = lambda k: next((a for a in ts[k]["areas"] if a["area"]["code"] == area), ts[k]["areas"][0])  # noqa: E731
        near = sorted((haversine_km(lat, lon, q[1], q[2]), q[0]) for q in self.kept["amedas"] if abs(q[1] - lat) < 0.8 and abs(q[2] - lon) < 0.9)
        st = next((c for d, c in near if d <= 40 and first(c, "temp") is not None), None)
        hs = next((c for d, c in near if d <= 80 and first(c, "humidity") is not None), None)
        gauge = next((c for d, c in near if d <= GAUGE_KM and first(c, "precipitation10m") is not None), None)
        t0, rh, ws = first(st, "temp"), first(hs, "humidity"), first(st, "wind")
        raw = [float(x) for a in ts[2]["areas"] if a["area"]["code"] == code for x in a.get("temps", []) if x not in ("", None)]
        if t0 is None and not raw:
            raise LookupError("no temperature")
        es = lambda t: 6.105 * math.exp(17.27 * t / (237.7 + t))  # noqa: E731
        e = None if t0 is None or rh is None else rh / 100 * es(t0)

        days_said = [t[:10] for t in ts[0].get("timeDefines") or []]
        codes, texts = mine(0).get("weatherCodes") or [], mine(0).get("weathers") or []
        today = self.now.astimezone(JST).date()
        n0 = days_said.index(today.isoformat()) if today.isoformat() in days_said else 0
        now_code, now_text = (codes[n0] if n0 < len(codes) else None), (texts[n0] if n0 < len(texts) else "")

        keep = self.blocks(area, f[0].get("reportDatetime") or iso(self.now))
        w = keep["w"]
        word = self.word(w, self.now)
        ten, hour = (first(gauge, "precipitation10m") or 0.0), (first(gauge, "precipitation1h") or 0.0)
        # a gauge tips at half a millimetre, so light rain leaves gaps of ten minutes: the last hour counts while rain is forecast
        wet = ten > 0 or (hour > 0 and word in WET)
        if gauge is None:  # nobody measures here: what is forecast for these hours
            wet = word in WET if word else str(now_code or "")[:1] in ("3", "4")
        if wet:
            cold = t0 is not None and t0 < (1.5 if word == "雨または雪" else 1.0)
            snow = word == "雪" or (word != "雨" and cold) or (word is None and str(now_code or "")[:1] == "4")
            wmo = 73 if snow else 95 if thunder(now_text) else 63
        elif word:
            wmo = 0 if word == "晴れ" else 3
        else:
            wmo = None if not now_code else wmo_from_jma(now_code) if str(now_code)[:1] in ("1", "2") else 3

        # chance of rain, for the six hours each is printed for
        slots = [(parse_iso(t), float(p)) for t, p in zip(ts[1].get("timeDefines") or [], mine(1).get("pops") or []) if p not in ("", None)]
        slots = [(t, p) for t, p in slots if t + 6 * H > self.now]
        pops = [p for _, p in slots][:4] or ([] if ts[1].get("timeDefines") else [float(x) for x in mine(1).get("pops", []) if x not in ("", None)][:4])

        lowhigh, week = self.temps(code, f), self.week(f, code)
        rows = []
        for k in range(3):
            d = (today + dt.timedelta(days=k)).isoformat()
            wk = week.get(d) or [None] * 4
            c = codes[days_said.index(d)] if d in days_said and days_said.index(d) < len(codes) else wk[0]
            if c is None:
                continue
            p = vmax([p for t, p in slots if t.astimezone(JST).date().isoformat() == d])
            lo, hi = lowhigh.get(d) or [None, None]
            lo, hi, p = lo if lo is not None else wk[2], hi if hi is not None else wk[3], p if p is not None else wk[1]
            rows.append({"d": d, "tmax": r1(hi), "tmin": r1(lo), "fmax": feels(hi, e, ws), "fmin": feels(lo, e, ws),
                         "pop": None if p is None else int(p), "rain_mm": None, "wmo": day_code(c)})
        tmax, tmin = vmax(raw + [t0]), vmin(raw + [t0])
        out = {"src": "JMA", "at": iso(self.latest), "temp": r1(t0), "feels": feels(t0, e, ws), "hum": r1(rh), "wmo": wmo,
               "tmax": r1(tmax), "tmin": r1(tmin), "fmax": feels(tmax, e, ws), "fmin": feels(tmin, e, ws),
               "pop": None if not pops else int(max(pops))}
        h = self.hours(w)
        if h:
            out["hours"] = h
        h3 = self.three(keep)
        if h3:
            out["h3"] = h3
        if rows:
            out["days"] = rows
        if len(slots) > 1 and all(b[0] - a[0] == 6 * H for a, b in zip(slots, slots[1:])):
            out["pop6"] = {"t0": iso(slots[0][0]), "p": [int(p) for _, p in slots[:5]]}
        return out


_run = {}


def weather(lat, lon, now):
    """For build.py: one place at a time, the same answers for the whole run."""
    if _run.get("now") != now:
        _run.update(now=now, jp=Japan(now))
    x = _run["jp"].at(lat, lon)
    _run["jp"].save()
    return x
