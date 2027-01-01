"""Taiwan: the township forecasts of the Central Weather Administration (中央氣象署) as issued.

    wx.h3     the weather of every three hours (the characters of sources.sky_code) with the temperature at their start
    wx.pop3   the chance of rain of the same three hours
    wx.hours  rain or snow, one character an hour as in the other countries, and "step": 3 because the CWA says it of three
              hours at a time
    wx.days   today and the next two days: the weather of the daytime, the largest chance of rain, lowest and highest temperature
    wx.uvmax  today's UV index as the CWA issues it

One zip holds all 368 townships (F-D0047-093, issued about every six hours, open data on AWS without a key); it is asked for
with its tag, so an unchanged issue is not sent again. Each place takes the township closest to it.

氣象法 (text of 2026-01-05), articles 17, 18 and 24: making forecasts for the public needs a permit and warnings are the CWA's
alone. Passing on the CWA's own forecast is neither when it is not changed and its name stands beside it: nothing is worked out
here for a time the CWA does not give, and no warning is passed on. Licence: 政府資料開放授權條款 (https://data.gov.tw/license)."""
import datetime as dt
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from .common import clean, get_tagged, haversine_km, iso, parse_iso, r1, vmax, vmin
from .sources import sky_code

URL = "https://cwaopendata.s3.ap-northeast-1.amazonaws.com/Forecast/F-D0047-093.zip"
STORE = Path("cache") / "v2_cwa.json"
TST = dt.timezone(dt.timedelta(hours=8))
NS = {"c": "urn:cwa:gov:tw:cwacommon:0.1"}
H = dt.timedelta(hours=1)
KEEP_H = 18.0  # an issue older than this is not shown any more (there are four a day)
REACH_KM = 40.0


def wmo(text, sure=False):
    """The CWA's words as a WMO code. [sure]: "局部" is rain here and there and says nothing certain of one place, as
    "所により" in Japan; it is shown as printed, but no "rain from 15:00" is made of it."""
    s = text or ""
    here = not (sure and "局部" in s)
    rain, snow = "雨" in s and here, ("雪" in s or "冰" in s) and here
    if rain and snow:
        return 66
    if snow:
        return 73
    if rain:
        return 95 if "雷" in s else 63
    if "霧" in s and "晨霧" not in s:
        return 45
    for word, code in (("晴時多雲", 1), ("晴", 0), ("多雲時陰", 3), ("多雲", 2), ("陰", 3)):
        if s.startswith(word):
            return code
    return None


def _txt(e, tag):
    return e.findtext(f".//c:{tag}", None, NS)


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _key(t):
    return (t if isinstance(t, dt.datetime) else parse_iso(t)).astimezone(TST).strftime("%Y-%m-%dT%H")


def towns(z, tail):
    """(name, latitude, longitude, {element name: [time rows]}) of every township in the files that end in [tail]."""
    for n in z.namelist():
        if not re.fullmatch(r"\d+" + tail, n):
            continue  # TAIWAN_... repeats the counties
        for loc in ET.fromstring(z.read(n)).iterfind(".//c:Location", NS):
            yield (_txt(loc, "LocationName"), _num(_txt(loc, "Latitude")), _num(_txt(loc, "Longitude")),
                   {e.findtext("c:ElementName", None, NS): e.findall("c:Time", NS) for e in loc.iterfind("c:WeatherElement", NS)})


def read(blob, asked):
    """{place id: the rows of its township}: "h" by the hour [temperature, feels like, humidity], "b" by three hours [words,
    chance of rain], "d" by the day [words of the daytime, UV index]; and when it was issued. [asked]: {id: [lat, lon]}."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    rows = [t for t in towns(z, "_72hr_CH.xml") if t[1] is not None and t[2] is not None]
    if not rows:
        raise LookupError("no townships in the file")
    first = next(n for n in z.namelist() if re.fullmatch(r"\d+_72hr_CH.xml", n))
    issued = iso(parse_iso(_txt(ET.fromstring(z.read(first)), "IssueTime")))
    out, want = {}, {}
    for i, (la, lo) in asked.items():
        km, t = min(((haversine_km(la, lo, t[1], t[2]), t) for t in rows), key=lambda x: x[0])
        if km > REACH_KM:
            continue
        el = t[3]
        at = lambda name, tag: {_key(_txt(x, "DataTime")): _num(_txt(x, tag)) for x in el.get(name, [])}  # noqa: E731
        temp, feel, hum = at("溫度", "Temperature"), at("體感溫度", "ApparentTemperature"), at("相對濕度", "RelativeHumidity")
        pop = {_key(_txt(x, "StartTime")): _num(_txt(x, "ProbabilityOfPrecipitation")) for x in el.get("3小時降雨機率", [])}
        sky = {_key(_txt(x, "StartTime")): _txt(x, "Weather") for x in el.get("天氣現象", [])}
        out[i] = {"town": t[0], "km": round(km, 1), "h": {k: [v, feel.get(k), hum.get(k)] for k, v in temp.items()},
                  "b": {k: [v, pop.get(k)] for k, v in sky.items()}, "d": {}}
        want.setdefault(t[:3], []).append(i)
    for name, la, lo, el in towns(z, "_Weekday_CH.xml"):
        for i in want.get((name, la, lo), ()):
            uv = {_key(_txt(x, "StartTime")): _num(_txt(x, "UVIndex")) for x in el.get("紫外線指數", [])}
            for x in el.get("天氣現象", []):
                k = _key(_txt(x, "StartTime"))
                if 5 <= int(k[11:]) < 18:  # the daytime: from 6 h, or from 12 h in the issue of noon
                    out[i]["d"][k[:10]] = [_txt(x, "Weather"), uv.get(k)]
    return out, issued


def update(places, now, store=None, fetch=get_tagged, log=print):
    """{place id: its rows}, from the store while the issue stays the same. The hours of today before a new issue's first
    stay as the last one had them. Every place ever asked for is read from a new issue: build.py and places.py share the store."""
    f = Path(store or STORE)
    try:
        kept = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    have, asked = kept.get("places") or {}, {**(kept.get("asked") or {}), **{p["id"]: [p["lat"], p["lon"]] for p in places}}
    try:
        blob, tag = fetch(URL, kept.get("tag") if asked == kept.get("asked") else None)
        if blob is not None:
            got, issued = read(blob, asked)
            today = _key(now)[:10]
            past = min(today, _key(now - 4 * H))  # the whole of today, for its highest and lowest
            for i, r in got.items():
                was = have.get(i) or {}
                for part in ("h", "b"):
                    start = min(r[part], default="9")
                    r[part] = {**{k: v for k, v in (was.get(part) or {}).items() if past <= k < start}, **r[part]}
                r["d"] = {**{k: v for k, v in (was.get("d") or {}).items() if k >= today}, **r["d"]}
            kept = {"tag": tag, "issued": issued, "asked": asked, "places": got}
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            log(f"cwa: issue of {issued}, {len(got)} of {len(asked)} places")
    except Exception as e:  # noqa: BLE001  the last issue stands while it is young enough
        log(f"cwa failed, the issue of {kept.get('issued')} stands: {clean(e)[:140]}")
    if not kept.get("issued") or (now - parse_iso(kept["issued"])).total_seconds() > KEEP_H * 3600:
        return {}
    return kept["places"]


def weather(r, now):
    """The record of one place at [now] from its township's rows; None when the hour we are in is missing."""
    here = now.astimezone(TST)
    t0 = here.replace(minute=0, second=0, microsecond=0)
    b0 = t0 - (t0.hour % 3) * H
    cur, block = r["h"].get(_key(t0)), r["b"].get(_key(b0))
    if not cur or cur[0] is None or not block:
        return None
    row = []
    for n in range(9):  # the three hours we are in and the next 24, while they run on
        x = r["b"].get(_key(b0 + 3 * n * H))
        if not x:
            break
        row.append((b0 + 3 * n * H, x[0], x[1], (r["h"].get(_key(b0 + 3 * n * H)) or [None])[0]))
    wet = lambda s: {63: "1", 95: "1", 66: "1", 73: "2"}.get(wmo(s, sure=True), "0")  # noqa: E731
    day = lambda s: None if s is None else int(s)  # noqa: E731
    ahead = [v for k, v in r["h"].items() if _key(t0) <= k < _key(t0 + 24 * H)]
    days = []
    for n in range(3):
        d = (here.date() + dt.timedelta(days=n)).isoformat()
        hs = [v for k, v in r["h"].items() if k[:10] == d]
        bs = [v for k, v in sorted(r["b"].items()) if k[:10] == d and k >= _key(b0)]
        if not hs or not bs:
            continue
        said = (r["d"].get(d) or [None])[0] if n or here.hour < 18 else None
        if said is None:  # no daytime left today: what is left of the day, rain first
            said = next((v[0] for v in bs if wet(v[0]) != "0"), bs[0][0])
        days.append({"d": d, "tmax": r1(vmax([v[0] for v in hs])), "tmin": r1(vmin([v[0] for v in hs])), "fmax": r1(vmax([v[1] for v in hs])),
                     "fmin": r1(vmin([v[1] for v in hs])), "pop": day(vmax([v[1] for v in bs])), "rain_mm": None, "wmo": wmo(said)})
    return {"src": "CWA", "at": iso(t0), "temp": r1(cur[0]), "feels": r1(cur[1]), "hum": r1(cur[2]), "wmo": wmo(block[0], sure=True),
            "tmax": r1(vmax([v[0] for v in ahead])), "tmin": r1(vmin([v[0] for v in ahead])), "fmax": r1(vmax([v[1] for v in ahead])),
            "fmin": r1(vmin([v[1] for v in ahead])), "pop": day(vmax([x[2] for x in row[:8]])),
            "uvmax": (r["d"].get(here.date().isoformat()) or [None, None])[1] if here.hour < 18 else None, "days": days,
            "hours": {"t0": iso(t0), "p": "".join(wet(x[1]) * 3 for x in row)[t0.hour % 3:][:24], "step": 3},
            "h3": {"t0": iso(b0), "w": "".join(sky_code(wmo(x[1])) for x in row), "t": [None if x[3] is None else int(x[3]) for x in row]},
            "pop3": {"t0": iso(b0), "p": [day(x[2]) for x in row]}}


_run = {}


def one(place, now, log=print):
    """For build.py: a city of v1."""
    if _run.get("now") != now:
        _run.update(now=now, rows=update([place], now, log=log))
    r = _run["rows"].get(place["id"])
    x = r and weather(r, now)
    if not x:
        raise LookupError(f"no CWA forecast for {place['id']}")
    return x
