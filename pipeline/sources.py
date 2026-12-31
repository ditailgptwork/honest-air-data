"""Data sources. Each function returns a small dict or None and raises on hard errors.

- OpenAQ v3: nearest fresh ground station (PM2.5, PM10, O3, NO2).
- MET Norway Locationforecast: weather outside Korea and Japan (CC BY 4.0).
- KMA short-range forecast: weather in Korea (official forecasts are relayed as issued).
- AirKorea real-time readings: the latest hour and its 1-hour grades for every Korean station, as published.
- The weather of Japan is read in jma.py (official forecasts are relayed as issued).
- USGS: M4.5+ earthquakes in the last 24 hours.
"""
import datetime as dt
import json
import math
import re
import time
import unicodedata

from .common import (apparent_temp, get_json, get_text, haversine_km, iso, parse_iso, r1, utcnow,
                     vmax, vmin, wmo_from_kma, wmo_from_met)

# ---------------------------------------------------------------- OpenAQ
OPENAQ = "https://api.openaq.org/v3"
UG_PER_PPM = {"o3": 1963.0, "no2": 1881.0}
WANT = ("pm25", "pm10", "o3", "no2")
SANE_MAX = {"pm25": 1500.0, "pm10": 3000.0, "o3": 1500.0, "no2": 1500.0}


LAST_DEBUG = {}
FRESH_H = 3.0   # a reading this recent is shown as the value now
CALIB_H = 6.0   # an older reading, up to this age, only corrects the model

# Providers whose licence forbids changing the data. AirKorea (KOGL Type 3, 출처표시·변경금지,
# data.go.kr 15073861) is shown exactly as published and never used to fit the model;
# OpenAQ names it "Korea Air Ministry of Environment".
NO_DERIV = ("airkorea", "korea air ministry of environment")


def no_deriv(provider):
    p = (provider or "").lower()
    return any(k in p for k in NO_DERIV)


def _provider(loc):
    return (loc.get("provider") or {}).get("name")


# Licence gate (legal_global.md 1.4). OpenAQ lists licences per location; the flags
# live on /v3/licenses. Rules: no licence -> not used; non-commercial -> not used;
# no-derivatives -> shown as published, never fitted; share-alike -> shown, not
# fitted; a licence we have not reviewed (custom terms) -> not used.
LICENCES = {}
HOLD = ("term", "condition", "proprietary", "unknown", "all rights reserved")  # custom terms: a person reviews first
HELD = {}  # licence name -> locations held back this run (for status notes)
# Terms we have read: Japan's 政府標準利用規約 2.0 is CC BY 4.0 compatible (commercial use and
# modification allowed with attribution).
REVIEWED_OK = ("政府標準利用規約", "government standard terms of use")
# Providers OpenAQ lists without a licence whose terms we checked at the source.
KNOWN = {"korea air ministry of environment": ("KOGL Type 3 (data.go.kr 15073861)", "show"),
         "airkorea": ("KOGL Type 3 (data.go.kr 15073861)", "show")}


# Station networks that the Play store description names with an official link (Not Fine 0.7.6, 2026-12-19).
# Google Play's misleading-claims policy wants every source the app shows listed there; three rejections came
# from sources the app could show but the description did not name. A station from any other network is not
# used, so the app cannot show an unlisted source. Add a network here only together with its line in the store
# description in all 29 languages (hazard_app/store/v076/nf_listing_0076_all.json).
LISTED = ("airnow", "european environment agency", "eea", "korea air ministry of environment", "airkorea",
          "ministry of the environment air pollutant wide area monitoring system", "epa ghana",
          "london air quality network", "airgradient", "clarity", "palas")
UNLISTED = {}  # provider -> locations skipped this run (for status notes)


def listed(provider):
    p = (provider or "").lower().strip()
    return bool(p) and any(k in p for k in LISTED)


def _known(loc):
    p = (_provider(loc) or "").lower()
    return next((v for k, v in KNOWN.items() if k in p), None)


def load_licences(key):
    """id -> flags, once per run. Missing table = every location is held back."""
    if LICENCES:
        return LICENCES
    j = get_json(f"{OPENAQ}/licenses", {"limit": 1000}, headers={"X-API-Key": key})
    for lic in j.get("results", []):
        LICENCES[lic.get("id")] = {
            "name": lic.get("name") or "",
            "commercial": lic.get("commercialUseAllowed") is not False,
            "modify": lic.get("modificationAllowed") is not False,
            "share_alike": bool(lic.get("shareAlikeRequired")),
        }
    return LICENCES


def licence_use(loc):
    """'fit' (show and fit), 'show' (show as published only) or None (do not use).

    The flags on /v3/licenses decide; a licence whose terms are custom (its name says
    terms/conditions) or that OpenAQ does not describe is held back."""
    refs = loc.get("licenses") or []
    if not refs:
        known = _known(loc)
        if known:
            return known[1]
        HELD["(none)"] = HELD.get("(none)", 0) + 1
        return None
    use = "fit"
    for x in refs:
        lic = LICENCES.get(x.get("id"))
        name = (x.get("name") or (lic or {}).get("name") or "").strip()
        plain = "".join(ch for ch in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(ch))
        custom = any(k in plain for k in HOLD) and not any(k in name or k in plain for k in REVIEWED_OK)
        if lic is None or custom or not lic.get("commercial", True):
            HELD[name or "(unnamed)"] = HELD.get(name or "(unnamed)", 0) + 1
            return None
        if not lic.get("modify", True) or lic.get("share_alike"):
            use = "show"
    if no_deriv(_provider(loc)):
        use = "show"
    return use


def _licence_text(loc):
    names = sorted({(x.get("name") or "").strip() for x in (loc.get("licenses") or []) if x.get("name")})
    if not names and _known(loc):
        names = [_known(loc)[0]]
    return ", ".join(names)


def openaq_nearest(lat, lon, key, radius_m=25000, max_age_h=CALIB_H, fresh_h=FRESH_H, pause=1.1, tries=3,
                   monitors_only=False):
    """Best nearby station with a PM2.5 reading no older than max_age_h.

    Order: reference monitors before low-cost sensors, a reading within fresh_h
    before an older one, then distance. Up to `tries` stations are asked for their
    latest values; the first with a usable PM2.5 wins. The result carries age_h
    (hours since the PM2.5 reading) so the caller decides whether to show it as
    the value now or use it only to correct the model."""
    headers = {"X-API-Key": key}
    j = get_json(f"{OPENAQ}/locations",
                 {"coordinates": f"{lat:.4f},{lon:.4f}", "radius": radius_m, "limit": 100}, headers=headers)
    now = utcnow()
    cands = []
    ages = []
    results = j.get("results", [])
    for loc in results:
        sensors = {s["id"]: s.get("parameter") or {} for s in loc.get("sensors", [])}
        if not any(p.get("name") == "pm25" for p in sensors.values()):
            continue
        last = (loc.get("datetimeLast") or {}).get("utc")
        age = None if not last else (now - parse_iso(last)).total_seconds() / 3600
        if age is not None:
            ages.append(age)
        if age is None or age > max_age_h:
            continue
        use = licence_use(loc)
        if use is None or (monitors_only and not loc.get("isMonitor")):
            continue
        if not listed(_provider(loc)):
            name = _provider(loc) or "(none)"
            UNLISTED[name] = UNLISTED.get(name, 0) + 1
            continue
        loc["_use"] = use
        c = loc.get("coordinates") or {}
        d = haversine_km(lat, lon, c.get("latitude", lat), c.get("longitude", lon))
        cands.append(((0 if loc.get("isMonitor") else 1, 0 if age <= fresh_h else 1, d), d, loc, sensors))
    cands.sort(key=lambda x: x[0])
    LAST_DEBUG.clear()
    LAST_DEBUG.update({"locations": len(results), "pm25_locations": len(ages), "usable": len(cands),
                       "monitors": sum(1 for x in cands if x[0][0] == 0),
                       "freshest_h": round(min(ages), 1) if ages else None})
    pick = None
    for _, d, loc, sensors in cands[:tries]:
        time.sleep(pause)
        lj = get_json(f"{OPENAQ}/locations/{loc['id']}/latest", headers=headers)
        pick = _reading(lj, loc, sensors, d, now, max_age_h, fresh_h)
        if pick:
            break
    if pick and not pick.get("fit_ok"):
        # Shown as published; the model is fitted to another open station nearby, if any.
        others = [x for x in cands if x[2].get("_use") == "fit"]
        LAST_DEBUG["open_candidates"] = len(others)
        for _, d, loc, sensors in others[:2]:
            time.sleep(pause)
            lj = get_json(f"{OPENAQ}/locations/{loc['id']}/latest", headers=headers)
            cal = _reading(lj, loc, sensors, d, now, max_age_h, fresh_h)
            if cal:
                pick["calib"] = cal
                break
    return pick


# AirGradient's readings come to OpenAQ already corrected for damp air, and in clean, damp air that takes too much away:
# 411 of them within 5 km of an official monitor on 2026-12-29 (humidity 60 % and more, reading under 9) read 1.4 where
# the monitors read 5.8, less than a third in the median. In dry air, and above 9, they agreed (India x0.9, Japan x0.9).
# The line below was fitted to those pairs; its geometric mean with the raw model came closest to the monitors (median
# factor 1.4 either way, against 3.2 as published). A value got this way is never shown as a measurement: the app says
# "model corrected with a reading" and names the sensor with the number it published.
DAMP_HUM, DAMP_TOP = 60.0, 9.0


def damp_value(obs, hum, base=None):
    """What a low AirGradient reading in damp air most likely stands for, or None when it needs no change.
    hum: relative humidity at the place; base: the raw model at the hour of the reading."""
    v = (obs or {}).get("pm25")
    if v is None or hum is None or obs.get("monitor") or (obs.get("provider") or "").strip().lower() != "airgradient":
        return None
    if hum < DAMP_HUM or v >= DAMP_TOP:
        return None
    up = 4.97 + 0.512 * v - 0.023 * (hum - 50.0)
    if base and base > 0:
        up = math.sqrt(up * base)
    return round(up, 1) if up > v else None


def _reading(lj, loc, sensors, d, now, max_age_h, fresh_h):
    vals = {}
    for r in lj.get("results", []):
        p = sensors.get(r.get("sensorsId")) or {}
        name = p.get("name")
        if name not in WANT:
            continue
        v = r.get("value")
        t = (r.get("datetime") or {}).get("utc")
        # A PM reading of exactly 0 is a sensor fault in practice; gases can be 0.
        if v is None or v < 0 or (v == 0 and name in ("pm25", "pm10")) or not t:
            continue
        age = (now - parse_iso(t)).total_seconds() / 3600
        if age > max_age_h:
            continue
        unit = (p.get("units") or "").lower()
        if name in UG_PER_PPM:
            if unit == "ppm":
                v *= UG_PER_PPM[name]
            elif unit == "ppb":
                v *= UG_PER_PPM[name] / 1000
        if v > SANE_MAX[name]:
            continue
        vals[name] = (r1(v), t, age)
    if "pm25" not in vals:
        return None
    _, t25, a25 = vals["pm25"]
    limit = fresh_h if a25 <= fresh_h else max_age_h
    out = {"src": "station", "station": loc.get("name"), "dist_km": round(d, 1),
           "provider": (loc.get("provider") or {}).get("name"), "monitor": bool(loc.get("isMonitor")),
           "licence": _licence_text(loc), "fit_ok": loc.get("_use") == "fit",
           "at": t25, "age_h": round(max(a25, 0.0), 2)}
    for name, (v, _, age) in vals.items():
        if age <= limit:
            out[name] = v
    return out


# ---------------------------------------------------------------- MET Norway
def metno_fetch(lat, lon):
    return get_json("https://api.met.no/weatherapi/locationforecast/2.0/complete",
                    {"lat": round(lat, 4), "lon": round(lon, 4)})


def metno_weather(lat, lon, tz=None, j=None):
    """j: an answer fetched earlier (v2 keeps one for up to three hours); None = ask now."""
    j = j or metno_fetch(lat, lon)
    now = utcnow()
    rows = [t for t in j["properties"]["timeseries"]
            if parse_iso(t["time"]) >= now - dt.timedelta(minutes=59)][:24]
    if not rows:
        return None

    def det(t, k):
        return t["data"]["instant"]["details"].get(k)

    def nxt(t):
        return t["data"].get("next_1_hours") or t["data"].get("next_6_hours") or {}

    cur = rows[0]
    temps = [det(t, "air_temperature") for t in rows]
    feels = [apparent_temp(det(t, "air_temperature"), det(t, "relative_humidity"), det(t, "wind_speed"))
             for t in rows]
    pops = [(nxt(t).get("details") or {}).get("probability_of_precipitation") for t in rows]
    uv = [det(t, "ultraviolet_index_clear_sky") for t in rows]
    rain = [(t["data"].get("next_1_hours") or {}).get("details", {}).get("precipitation_amount") for t in rows]
    t0 = det(cur, "air_temperature")
    return {
        "src": "MET Norway", "at": cur["time"],
        "temp": r1(t0), "feels": apparent_temp(t0, det(cur, "relative_humidity"), det(cur, "wind_speed")),
        "hum": r1(det(cur, "relative_humidity")),
        "wmo": wmo_from_met((nxt(cur).get("summary") or {}).get("symbol_code")),
        "tmax": r1(vmax(temps)), "tmin": r1(vmin(temps)), "fmax": r1(vmax(feels)), "fmin": r1(vmin(feels)),
        "pop": None if vmax(pops) is None else int(round(vmax(pops))),
        "uvmax_clear": r1(vmax(uv)),
        "rain_mm": r1(sum(x for x in rain if x)), "rain_h": sum(1 for x in rain if x and x >= 0.1),
        "days": metno_days(j["properties"]["timeseries"], tz),
        "hours": met_hours(rows),
    }


def met_pcode(t):
    """0.7.2: "0" dry, "1" rain, "2" snow for one MET Norway hour, by its own symbol and amount."""
    n1 = t["data"].get("next_1_hours") or {}
    sym = (n1.get("summary") or {}).get("symbol_code") or ""
    mm = (n1.get("details") or {}).get("precipitation_amount")
    if "snow" in sym:
        return "2"
    if any(w in sym for w in ("rain", "sleet", "thunder")) or (mm is not None and mm >= 0.1):
        return "1"
    return "0"


def chance_code(v):
    """An hour's own chance of rain in tens as one character: "0".."9", "A" = 100 %, "-" = the source gives none."""
    if v is None:
        return "-"
    n = int(v) // 10
    return "A" if n >= 10 else str(max(0, n))


def sky_code(wmo):
    """The weather of an hour as one character: 0 fine, 1 cloudy, 2 rain, 3 rain or snow, 4 snow (as in the JMA's h3),
    5 partly cloudy, 6 fog, 7 thunder, "-" not given."""
    if wmo is None:
        return "-"
    if wmo in (66, 67):
        return "3"
    if wmo in (71, 73, 75, 77, 85, 86):
        return "4"
    return {0: "0", 1: "0", 2: "5", 3: "1", 45: "6", 48: "6"}.get(wmo, "7" if wmo >= 95 else "2")


def by_hour(t0, p, c, w, t):
    """wx.hours: "p" the type of each hour, and what the source gives with it. "c" (chance_code): until 2027-01 only the
    day's largest chance was sent, so the app could not tell whether a 40 % belonged to the hours still ahead. "w"
    (sky_code) and "t" (whole degrees): the weather by the hour."""
    out = {"t0": iso(t0), "p": "".join(p)}
    if "".join(c).strip("-"):
        out["c"] = "".join(c)
    if "".join(w).strip("-") and any(x is not None for x in t):
        out["w"], out["t"] = "".join(w), [None if x is None else int(math.floor(x + 0.5)) for x in t]
    return out


def met_hours(rows):
    """0.7.2: {"t0": the first hour (UTC), "p": one character an hour, "c": its chance, "w" and "t": its sky and
    temperature}, while the hours run on without a gap."""
    if not rows:
        return None
    t0 = parse_iso(rows[0]["time"])
    p, c, w, deg = [], [], [], []
    for i, t in enumerate(rows):
        if parse_iso(t["time"]) != t0 + dt.timedelta(hours=i):
            break
        n1 = t["data"].get("next_1_hours") or {}
        p.append(met_pcode(t))
        c.append(chance_code((n1.get("details") or {}).get("probability_of_precipitation")))
        w.append(sky_code(wmo_from_met((n1.get("summary") or {}).get("symbol_code"))))
        deg.append(((t["data"].get("instant") or {}).get("details") or {}).get("air_temperature"))
    return by_hour(t0, p, c, w, deg) if p else None


def metno_days(ts, tz, n=3):
    """0.7.1: today, tomorrow and the day after by the city's clock: min/max (and feels-like), the largest chance of
    rain and the rain total, as MET Norway gives them. Used by the app for 'umbrella? what to wear?'."""
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(tz) if tz else dt.timezone.utc
    except Exception:  # noqa: BLE001
        zone = dt.timezone.utc
    by = {}
    for t in ts:
        d = parse_iso(t["time"]).astimezone(zone).date().isoformat()
        by.setdefault(d, []).append(t)
    today = utcnow().astimezone(zone).date()
    out = []
    for k in range(n):
        d = (today + dt.timedelta(days=k)).isoformat()
        rows = by.get(d) or []
        if not rows:
            continue
        det = lambda t, x: t["data"]["instant"]["details"].get(x)  # noqa: E731
        temps = [det(t, "air_temperature") for t in rows]
        feels = [apparent_temp(det(t, "air_temperature"), det(t, "relative_humidity"), det(t, "wind_speed")) for t in rows]
        nxt = lambda t: t["data"].get("next_1_hours") or t["data"].get("next_6_hours") or {}  # noqa: E731
        pops = [(nxt(t).get("details") or {}).get("probability_of_precipitation") for t in rows]
        rain = [((t["data"].get("next_1_hours") or {}).get("details") or {}).get("precipitation_amount") for t in rows]
        if not any(x is not None for x in rain):
            rain = [((t["data"].get("next_6_hours") or {}).get("details") or {}).get("precipitation_amount") for t in rows[::6]]
        mid = min(rows, key=lambda t: abs(parse_iso(t["time"]).astimezone(zone).hour - 13))
        out.append({"d": d, "tmax": r1(vmax(temps)), "tmin": r1(vmin(temps)), "fmax": r1(vmax(feels)), "fmin": r1(vmin(feels)),
                    "pop": None if vmax(pops) is None else int(round(vmax(pops))),
                    "rain_mm": r1(sum(x for x in rain if x)), "wmo": wmo_from_met((nxt(mid).get("summary") or {}).get("symbol_code"))})
    return out


# ---------------------------------------------------------------- KMA (Korea)
KMA = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"
KMA_TIMEOUT = (6, 20)  # data.go.kr is sometimes unreachable from abroad: fail fast, fall back to MET Norway


def kma_grid(lat, lon):
    """Lat/lon to KMA 5 km Lambert grid (nx, ny), from the KMA open API guide."""
    re_, grid, slat1, slat2, olon, olat, xo, yo = 6371.00877, 5.0, 30.0, 60.0, 126.0, 38.0, 43, 136
    rad = math.pi / 180.0
    re_ /= grid
    slat1, slat2, olon, olat = slat1 * rad, slat2 * rad, olon * rad, olat * rad
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(
        math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5))
    sf = math.pow(math.tan(math.pi * 0.25 + slat1 * 0.5), sn) * math.cos(slat1) / sn
    ro = re_ * sf / math.pow(math.tan(math.pi * 0.25 + olat * 0.5), sn)
    ra = re_ * sf / math.pow(math.tan(math.pi * 0.25 + lat * rad * 0.5), sn)
    theta = lon * rad - olon
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn
    return int(math.floor(ra * math.sin(theta) + xo + 0.5)), int(math.floor(ro - ra * math.cos(theta) + yo + 0.5))


def _kma_items(j):
    head = j["response"]["header"]
    if head.get("resultCode") != "00":
        raise RuntimeError(f"KMA {head.get('resultCode')} {head.get('resultMsg')}")
    return j["response"]["body"]["items"]["item"]


KMA_CATS = ("TMP", "REH", "WSD", "POP", "PTY", "SKY", "PCP", "TMN", "TMX")


def kma_weather(lat, lon, key, store=None):
    """store: {grid: {"base", "items"}} keeps the village forecast between runs (a new one comes every 3 hours)."""
    nx, ny = kma_grid(lat, lon)
    kst = utcnow() + dt.timedelta(hours=9)
    b = kst - dt.timedelta(minutes=45)
    now_items = _kma_items(get_json(f"{KMA}/getUltraSrtNcst", {
        "serviceKey": key, "pageNo": 1, "numOfRows": 30, "dataType": "JSON",
        "base_date": b.strftime("%Y%m%d"), "base_time": b.strftime("%H00"), "nx": nx, "ny": ny},
        timeout=KMA_TIMEOUT, tries=2))
    cur = {i["category"]: i["obsrValue"] for i in now_items}
    b2 = kst - dt.timedelta(minutes=15)
    hours = [h for h in (2, 5, 8, 11, 14, 17, 20, 23) if h <= b2.hour]
    if hours:
        bd, bt = b2.strftime("%Y%m%d"), f"{max(hours):02d}00"
    else:
        bd, bt = (b2 - dt.timedelta(days=1)).strftime("%Y%m%d"), "2300"
    kept = (store or {}).get(f"{nx},{ny}")
    if kept and kept.get("base") == bd + bt:
        fc_items = [dict(zip(("fcstDate", "fcstTime", "category", "fcstValue"), x)) for x in kept["items"]]
    else:
        fc_items = _kma_items(get_json(f"{KMA}/getVilageFcst", {
            "serviceKey": key, "pageNo": 1, "numOfRows": 1000, "dataType": "JSON",
            "base_date": bd, "base_time": bt, "nx": nx, "ny": ny},
            timeout=KMA_TIMEOUT, tries=2))
        if store is not None:
            store[f"{nx},{ny}"] = {"base": bd + bt, "items": [[i["fcstDate"], i["fcstTime"], i["category"], i["fcstValue"]]
                                                              for i in fc_items if i["category"] in KMA_CATS]}
    fc = {}
    for i in fc_items:
        fc.setdefault(i["fcstDate"] + i["fcstTime"], {})[i["category"]] = i["fcstValue"]
    now_key = kst.strftime("%Y%m%d%H00")
    keys = [k for k in sorted(fc) if k >= now_key][:24]
    num = lambda v: None if v in (None, "", "-") else float(v)  # noqa: E731
    temps = [num(fc[k].get("TMP")) for k in keys]
    feels = [apparent_temp(num(fc[k].get("TMP")), num(fc[k].get("REH")), num(fc[k].get("WSD"))) for k in keys]
    pops = [num(fc[k].get("POP")) for k in keys]
    t0, rh, ws = num(cur.get("T1H")), num(cur.get("REH")), num(cur.get("WSD"))
    sky = fc[keys[0]].get("SKY") if keys else None
    return {
        "src": "KMA", "at": iso(b.replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=9)),
        "temp": r1(t0), "feels": apparent_temp(t0, rh, ws), "hum": r1(rh),
        "wmo": wmo_from_kma(sky, cur.get("PTY")),
        "tmax": r1(vmax(temps + [t0])), "tmin": r1(vmin(temps + [t0])),
        "fmax": r1(vmax(feels)), "fmin": r1(vmin(feels)),
        "pop": None if vmax(pops) is None else int(vmax(pops)),
        "grid": [nx, ny],
        "days": kma_days(fc, kst, num),
        "hours": kma_hours(fc, keys),
        "call": kma_call(fc, kst),  # forecast scoring (rainbook.py); build.py takes it out before publishing
    }


def kma_pcode(row):
    """0.7.2: "0" dry, "1" rain, "2" snow by KMA's precipitation type as issued (PTY 1 rain, 2 rain/snow, 3 snow,
    4 shower)."""
    pty = str((row or {}).get("PTY") or "0").strip()
    return "2" if pty == "3" else ("1" if pty in ("1", "2", "4") else "0")


def kma_hours(fc, keys):
    """0.7.2: the village forecast's next 24 hours as one character an hour from t0 (UTC), with each hour's POP, sky and
    TMP; stops at a missing hour."""
    if not keys:
        return None
    t0 = dt.datetime.strptime(keys[0], "%Y%m%d%H%M").replace(tzinfo=dt.timezone.utc) - dt.timedelta(hours=9)
    p, c, w, t = [], [], [], []
    num = lambda v: float(v) if str(v or "").strip().lstrip("-").replace(".", "", 1).isdigit() else None  # noqa: E731
    for i in range(24):
        k = (t0 + dt.timedelta(hours=9 + i)).strftime("%Y%m%d%H%M")
        if k not in fc:
            break
        p.append(kma_pcode(fc[k]))
        c.append(chance_code(num(fc[k].get("POP"))))
        sky, pty = num(fc[k].get("SKY")), num(fc[k].get("PTY"))
        w.append("-" if sky is None and not pty else sky_code(wmo_from_kma(sky, pty)))
        t.append(num(fc[k].get("TMP")))
    return by_hour(t0, p, c, w, t) if p else None


def kma_days(fc, kst, num, n=3):
    """0.7.1: today and the next two days of the KMA village forecast as issued (TMN/TMX when given, else the hourly
    TMP range; the largest POP; PCP summed when it is a number; SKY/PTY around 13 h)."""
    out = []
    for k in range(n):
        day = (kst + dt.timedelta(days=k)).strftime("%Y%m%d")
        ks = [x for x in sorted(fc) if x.startswith(day)]
        if not ks:
            continue
        temps = [num(fc[x].get("TMP")) for x in ks]
        feels = [apparent_temp(num(fc[x].get("TMP")), num(fc[x].get("REH")), num(fc[x].get("WSD"))) for x in ks]
        pops = [num(fc[x].get("POP")) for x in ks]
        tmx = next((num(fc[x]["TMX"]) for x in ks if fc[x].get("TMX") not in (None, "", "-")), None)
        tmn = next((num(fc[x]["TMN"]) for x in ks if fc[x].get("TMN") not in (None, "", "-")), None)
        mm = 0.0
        for x in ks:
            v = str(fc[x].get("PCP") or "")
            m = re.match(r"([0-9.]+)", v.replace("~", " ").strip())
            if m and "없음" not in v:
                mm += float(m.group(1))
        mid = min(ks, key=lambda x: abs(int(x[8:10]) - 13))
        out.append({"d": f"{day[:4]}-{day[4:6]}-{day[6:]}",
                    "tmax": r1(tmx if tmx is not None else vmax(temps)), "tmin": r1(tmn if tmn is not None else vmin(temps)),
                    "fmax": r1(vmax(feels)), "fmin": r1(vmin(feels)),
                    "pop": None if vmax(pops) is None else int(vmax(pops)), "rain_mm": r1(mm),
                    "wmo": wmo_from_kma(fc[mid].get("SKY"), fc[mid].get("PTY"))})
    return out


def kma_call(fc, kst, h0=6, h1=21):
    """Forecast scoring (rainbook.py): tomorrow's daytime call from the village forecast as issued - rain or snow (PTY
    above 0) in any hour h0..h1 local is a 1. None unless every one of those hours is in the forecast."""
    day = (kst + dt.timedelta(days=1)).strftime("%Y%m%d")
    rows = [fc.get(f"{day}{h:02d}00") for h in range(h0, h1 + 1)]
    if any(r is None for r in rows):
        return None
    pops = []
    for r in rows:
        try:
            pops.append(int(float(r.get("POP"))))
        except (TypeError, ValueError):
            pass
    return {"d": f"{day[:4]}-{day[4:6]}-{day[6:]}", "fc": 1 if any(kma_pcode(r) != "0" for r in rows) else 0,
            "pop": max(pops) if pops else None}


# ---------------------------------------------------------------- USGS
KOREA_BOX = (32.5, 43.5, 123.5, 132.0)  # lat min, lat max, lon min, lon max


def usgs_quakes():
    j = get_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson")
    out = []
    for feat in j.get("features", []):
        p = feat.get("properties") or {}
        c = (feat.get("geometry") or {}).get("coordinates") or [None, None, None]
        if p.get("time") is None or c[1] is None or c[0] is None:
            continue
        if KOREA_BOX[0] <= c[1] <= KOREA_BOX[1] and KOREA_BOX[2] <= c[0] <= KOREA_BOX[3]:
            continue  # 지진관측법 §16: only KMA announces quakes in and around Korea
        out.append({"mag": p.get("mag"), "place": p.get("place"), "status": p.get("status"),
                    "t": iso(dt.datetime.fromtimestamp(p["time"] / 1000, dt.timezone.utc)),
                    "lat": c[1], "lon": c[0], "depth_km": c[2]})
    return sorted(out, key=lambda q: q["t"], reverse=True)


# ---------------------------------------------------------------- AirKorea (Korea)
# 한국환경공단_에어코리아_대기오염정보 (data.go.kr 15073861, 공공누리 제3유형: 출처표시·변경금지).
# One call per run returns the latest hour of every station in the country (sidoName=전국); a development
# account allows 500 calls a day. ver=1.3 adds the 1-hour grades (pm25Grade1h, pm10Grade1h).
AIRKOREA = "https://apis.data.go.kr/B552584/ArpltnInforInqireSvc/getCtprvnRltmMesureDnsty"
AK_GRADES = ("1", "2", "3", "4")  # 좋음, 보통, 나쁨, 매우나쁨
KST = dt.timezone(dt.timedelta(hours=9))


def airkorea_time(s):
    """'2026-11-10 20:00' in KST (midnight may be written 24:00) -> UTC ISO."""
    day, hm = s.strip().split()
    h, m = (int(x) for x in hm.split(":"))
    return iso(dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=KST) + dt.timedelta(hours=h, minutes=m))


def _ak_num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None  # "-" while a monitor is checked or offline
    return x if x >= 0 else None


def _ak_error(text):
    """data.go.kr answers key problems in XML even when JSON was asked for."""
    for tag in ("returnAuthMsg", "resultMsg", "errMsg"):  # the most telling first
        m = re.search(rf"<{tag}>([^<]+)<", text)
        if m:
            return m.group(1).strip()
    return " ".join(text.split())[:120]


def airkorea_now(key, tries=2):
    """stationName -> the latest published hour: at, pm25, pm10, o3, no2 (ug/m3) and the 1-hour grades."""
    params = {"serviceKey": key, "returnType": "json", "numOfRows": 1000, "pageNo": 1,
              "sidoName": "전국", "ver": "1.3"}
    last = None
    for attempt in range(tries):
        try:
            text = get_text(AIRKOREA, params, timeout=KMA_TIMEOUT)
            break
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2.0 * (attempt + 1))
    else:
        raise RuntimeError(f"AirKorea: {last}")
    try:
        j = json.loads(text)
    except ValueError:
        raise RuntimeError(f"AirKorea: {_ak_error(text)}") from None
    resp = j.get("response") or {}
    head = resp.get("header") or {}
    if str(head.get("resultCode", "00")) != "00":
        raise RuntimeError(f"AirKorea {head.get('resultCode')} {head.get('resultMsg')}")
    out = {}
    for it in (resp.get("body") or {}).get("items") or []:
        name = (it.get("stationName") or "").strip()
        try:
            at = airkorea_time(it.get("dataTime") or "")
        except (ValueError, AttributeError):
            continue
        if not name:
            continue
        row = {"at": at, "pm25": _ak_num(it.get("pm25Value")), "pm10": _ak_num(it.get("pm10Value"))}
        for k in ("o3", "no2"):
            v = _ak_num(it.get(f"{k}Value"))
            row[k] = round(v * UG_PER_PPM[k], 1) if v is not None else None
        grade = {k: int(g) for k, g in (("pm25", str(it.get("pm25Grade1h") or "").strip()),
                                        ("pm10", str(it.get("pm10Grade1h") or "").strip())) if g in AK_GRADES}
        if grade:
            row["grade"] = grade
        out[name] = row
    return out


# 0.7.1: the national PM forecast as issued (대기질 예보통보; the same service and key as the readings above). In the
# app it is the air of today, tomorrow and the day after in Korea, with AirKorea's own grade words (no change).
AK_FC = "https://apis.data.go.kr/B552584/ArpltnInforInqireSvc/getMinuDustFrcstDspth"
AK_FC_WORDS = {"좋음": 1, "보통": 2, "나쁨": 3, "매우나쁨": 4}
# the forecast's 19 regions (경기 and 강원 each split in two) for the Korean cities in cities.json
KR_FC_REGION = {
    "seoul": "서울", "busan": "부산", "incheon": "인천", "daegu": "대구", "daejeon": "대전", "gwangju": "광주",
    "ulsan": "울산", "sejong": "세종", "suwon": "경기남부", "seongnam": "경기남부", "pyeongtaek": "경기남부",
    "goyang": "경기북부", "uijeongbu": "경기북부", "cheongju": "충북", "chungju": "충북", "cheonan": "충남",
    "jeonju": "전북", "gunsan": "전북", "changwon": "경남", "jinju": "경남", "pohang": "경북", "andong": "경북",
    "chuncheon": "영서", "wonju": "영서", "gangneung": "영동", "mokpo": "전남", "yeosu": "전남", "jeju": "제주",
}


def ak_issue(s):
    """'2026-12-01 05시 발표' -> that hour in KST (None if unreadable)."""
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})\s+(\d{1,2})\s*시", str(s or ""))
    if not m:
        return None
    return dt.datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=KST) + dt.timedelta(hours=int(m.group(2)))


def ak_grades(s):
    """'서울 : 보통,제주 : 좋음,...' -> {region: 1-4}; a region with any other word is left out."""
    out = {}
    for part in str(s or "").split(","):
        if ":" not in part:
            continue
        region, word = (x.strip() for x in part.split(":", 1))
        g = AK_FC_WORDS.get(word.replace(" ", ""))
        if region and g:
            out[region] = g
    return out


def airkorea_forecast(key, now=None):
    """{region: {date: {"pm10": 1-4, "pm25": 1-4}}} from the latest issue for each date, today on. Issued at 05, 11,
    17 and 23 h KST; before 06 h yesterday's issues are read too (their 23 h issue covers today)."""
    kst = (now or utcnow()).astimezone(KST)
    today = kst.date().isoformat()
    best = {}
    for d in [kst.date()] + ([kst.date() - dt.timedelta(days=1)] if kst.hour < 6 else []):
        text = get_text(AK_FC, {"serviceKey": key, "returnType": "json", "numOfRows": 100, "pageNo": 1,
                                "searchDate": d.isoformat()}, timeout=KMA_TIMEOUT)
        try:
            j = json.loads(text)
        except ValueError:
            raise RuntimeError(f"AirKorea forecast: {_ak_error(text)}") from None
        resp = j.get("response") or {}
        head = resp.get("header") or {}
        if str(head.get("resultCode", "00")) != "00":
            raise RuntimeError(f"AirKorea forecast {head.get('resultCode')} {head.get('resultMsg')}")
        for it in (resp.get("body") or {}).get("items") or []:
            code = str(it.get("informCode") or "").strip().upper().replace(".", "")
            day = str(it.get("informData") or "").strip()
            issued = ak_issue(it.get("dataTime"))
            grades = ak_grades(it.get("informGrade"))
            if code not in ("PM10", "PM25") or not day or day < today or issued is None or not grades:
                continue
            if (day, code) not in best or issued > best[(day, code)][0]:
                best[(day, code)] = (issued, grades)
    out = {}
    for (day, code), (_, grades) in sorted(best.items()):
        for region, g in grades.items():
            out.setdefault(region, {}).setdefault(day, {})[code.lower()] = g
    return out
