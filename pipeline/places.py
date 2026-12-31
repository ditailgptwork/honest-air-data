"""v2: the v1 record for about three thousand places (places.json), in small files.

    site/v2/c/<CC>/<k>.json   the places of one neighbourhood group, the same fields as a city in v1
    site/v2/status.json       counts and notes of the run

Runs after build.py in the same job. The 108 cities of v1 are copied from this run's v1 files (they carry
the forecast score, the plant radiation and so on). The other places get: the nearest listed station from
stations.py, the CAMS series fitted to it, and the weather of the service their country allows. A failure
here never touches v1."""
import datetime as dt
import json
import math
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import bias, cams, kafun, kma_pollen, kma_uv, official as agencies, pollen, sources
from .build import (ATTR, LIVE, POLICY, borrow_fits, choose_air, cross_sources, fit_model, is_airkorea, official,
                    ratios_at_reading, suspect, undamped, write)
from .common import apparent_temp, clean, get_json, haversine_km, iso, parse_iso, r1, utcnow, vmax, vmin, wmo_from_jma
from .stations import Stations

SITE2 = Path("site/v2")
LIVE2 = LIVE.rsplit("/", 1)[0] + "/v2"
MET_STORE, KMA_STORE, JMA_STORE, BIAS_STORE = (Path("cache") / f"v2_{n}.json" for n in ("met", "kma", "jma", "bias"))
MET_KEEP_H = 3.0
KEEP_WX_H = 3.0
FAR_KM = 40.0  # where only readings may be shown, a station up to this far is better than an empty screen (its distance is on it)
# JMA writes two of its areas into the neighbouring office's file
JMA_FILE = {"014030": "014100", "460040": "460100"}
ATTR2 = {
    "cpcb": "Central Pollution Control Board (CPCB), India: Real time Air Quality Index, data.gov.in, published under the "
            "Government Open Data License - India. Readings are not yet validated.",
    "moenv": "環境部 (Ministry of Environment), 空氣品質指標(AQI), Open Government Data License 1.0: https://data.gov.tw/license",
    "hkepd": "Environmental Protection Department, HKSAR Government, via DATA.GOV.HK (https://data.gov.hk/en/terms-and-conditions)",
    **agencies.ATTR,
    "kafun": kafun.ATTR,
    "pollen": f"Pollen: contains modified Copernicus Atmosphere Monitoring Service information {utcnow().year} (CAMS European air "
              "quality forecasts, CC BY 4.0). A model forecast that CAMS calls experimental, not a pollen count. Levels after "
              "MeteoSwiss (olive: Spanish Aerobiology Network).",
}
DET = ("air_temperature", "relative_humidity", "wind_speed", "ultraviolet_index_clear_sky")


def load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- weather
def met_pack(j, now, hours=78):
    """One MET Norway answer as short rows: what sources.metno_weather reads, for the next three days."""
    end, out = now + dt.timedelta(hours=hours), []
    for t in j["properties"]["timeseries"]:
        if parse_iso(t["time"]) > end:
            break
        d = t["data"]
        row = [t["time"]] + [d["instant"]["details"].get(k) for k in DET]
        for k in ("next_1_hours", "next_6_hours"):
            n = d.get(k)
            row += [None, None, None] if not n else [(n.get("summary") or {}).get("symbol_code"),
                                                     (n.get("details") or {}).get("precipitation_amount"),
                                                     (n.get("details") or {}).get("probability_of_precipitation")]
        out.append(row)
    return out


def met_unpack(rows):
    def nxt(s, mm, pop):
        return None if s is None and mm is None else {"summary": {"symbol_code": s}, "details": {
            k: v for k, v in (("precipitation_amount", mm), ("probability_of_precipitation", pop)) if v is not None}}
    ts = []
    for r in rows:
        d = {"instant": {"details": {k: v for k, v in zip(DET, r[1:5]) if v is not None}}}
        for k, a in (("next_1_hours", r[5:8]), ("next_6_hours", r[8:11])):
            n = nxt(*a)
            if n:
                d[k] = n
        ts.append({"time": r[0], "data": d})
    return {"properties": {"timeseries": ts}}


def met_all(places, now, store, notes, fetch=sources.metno_fetch, workers=4):
    """id -> weather. An answer is kept for three hours; the hour shown is read from it again every run."""
    def one(p):
        kept = store.get(p["id"])
        old = kept and (now - parse_iso(kept["t"])).total_seconds() > MET_KEEP_H * 3600
        if not kept or old:
            for attempt in range(2):
                try:
                    kept = store[p["id"]] = {"t": iso(now), "r": met_pack(fetch(p["lat"], p["lon"]), now)}
                    asked.append(1)
                    break
                except Exception as e:  # noqa: BLE001
                    err = clean(e)[:90]
                    time.sleep(1.5 * (attempt + 1))
            else:
                bad.append(f"{p['id']}: {err}")
                if not kept or (now - parse_iso(kept["t"])).total_seconds() > 12 * 3600:
                    return p["id"], None
        try:
            return p["id"], sources.metno_weather(p["lat"], p["lon"], p.get("tz"), j=met_unpack(kept["r"]))
        except Exception as e:  # noqa: BLE001
            bad.append(f"{p['id']}: {clean(e)[:90]}")
            return p["id"], None
    asked, bad = [], []
    with ThreadPoolExecutor(workers) as ex:
        out = dict(ex.map(one, places))
    notes.append(f"met: {len(asked)} asked, {len(places) - len(asked)} read from the store, {len(bad)} failed {bad[:3]}")
    return out


def kma_all(places, now, store, key, notes, fetch=sources.kma_weather, workers=3):
    out, fails = {}, []

    def one(p):
        if len(fails) >= 12:  # the service is down: stop asking
            return p["id"], None
        try:
            w = fetch(p["lat"], p["lon"], key, store)
            w.pop("call", None)
            return p["id"], w
        except Exception as e:  # noqa: BLE001
            fails.append(f"{p['id']}: {clean(e)[:80]}")
            return p["id"], None
    with ThreadPoolExecutor(workers) as ex:
        out = dict(ex.map(one, places))
    notes.append(f"kma: {sum(1 for v in out.values() if v)} of {len(places)}, failed {len(fails)} {fails[:2]}")
    return out


def jma_points(now, fetch=get_json):
    """Every point JMA gives a temperature forecast for: office, area, AMeDAS station, where it is. Kept a month."""
    kept = load(JMA_STORE, {})
    if kept.get("points") and (now - parse_iso(kept["t"])).days < 30:
        return kept
    areas = fetch(f"{sources.JMA}/forecast/const/forecast_area.json")
    table = fetch(f"{sources.JMA}/amedas/const/amedastable.json")
    at = {k: (v["lat"][0] + v["lat"][1] / 60, v["lon"][0] + v["lon"][1] / 60) for k, v in table.items()}
    pts = [[office, a["class10"], code, round(at[code][0], 3), round(at[code][1], 3)]
           for office, rows in areas.items() for a in rows for code in a.get("amedas") or [] if code in at]
    hum = [[k, round(v[0], 3), round(v[1], 3), table[k].get("elems", "")] for k, v in at.items()]
    kept = {"t": iso(now), "points": pts, "amedas": hum}
    JMA_STORE.parent.mkdir(parents=True, exist_ok=True)
    JMA_STORE.write_text(json.dumps(kept), encoding="utf-8")
    return kept


def jma_all(places, now, notes, fetch=get_json, text=sources.get_text, pause=0.15):
    """JMA's forecast as issued for the area each place is in, with the nearest AMeDAS station's reading."""
    tab = jma_points(now, fetch)
    latest = parse_iso(text(f"{sources.JMA}/amedas/data/latest_time.txt").strip())
    obs = fetch(f"{sources.JMA}/amedas/data/map/{latest.strftime('%Y%m%d%H%M00')}.json")
    first = lambda c, k: ((obs.get(c) or {}).get(k) or [None])[0]  # noqa: E731
    offices, out, bad = {}, {}, []
    for p in places:
        try:
            _, office, area, code = min((haversine_km(p["lat"], p["lon"], q[3], q[4]), q[0], q[1], q[2]) for q in tab["points"])
            if office not in offices:
                offices[office] = fetch(f"{sources.JMA}/forecast/data/forecast/{JMA_FILE.get(office, office)}.json")
                time.sleep(pause)
            ts = offices[office][0]["timeSeries"]
            pickd = lambda k: next((a for a in ts[k]["areas"] if a["area"]["code"] == area), ts[k]["areas"][0])  # noqa: E731
            a0 = pickd(0)
            pops = [float(x) for x in pickd(1).get("pops", []) if x not in ("", None)][:4]
            temps = [float(x) for a in ts[2]["areas"] if a["area"]["code"] == code for x in a.get("temps", []) if x not in ("", None)]
            near = sorted((haversine_km(p["lat"], p["lon"], q[1], q[2]), q[0]) for q in tab["amedas"] if abs(q[1] - p["lat"]) < 0.8 and abs(q[2] - p["lon"]) < 0.9)
            st = next((c for d, c in near if d <= 40 and first(c, "temp") is not None), None)
            hs = next((c for d, c in near if d <= 80 and first(c, "humidity") is not None), None)
            t0, rh = first(st, "temp"), first(hs, "humidity")
            ws = first(st, "wind")
            tmax, tmin = vmax(temps + [t0]), vmin(temps + [t0])
            if t0 is None and not temps:
                raise LookupError("no temperature")
            out[p["id"]] = {"src": "JMA", "at": iso(latest), "temp": r1(t0), "feels": apparent_temp(t0, rh, ws), "hum": r1(rh),
                            "wmo": wmo_from_jma((a0.get("weatherCodes") or [None])[0], (a0.get("weathers") or [""])[0]),
                            "tmax": r1(tmax), "tmin": r1(tmin), "fmax": apparent_temp(tmax, rh, ws), "fmin": apparent_temp(tmin, rh, ws),
                            "pop": None if not pops else int(max(pops))}
        except Exception as e:  # noqa: BLE001
            bad.append(f"{p['id']}: {clean(e)[:80]}")
    notes.append(f"jma: {len(out)} of {len(places)} from {len(offices)} offices, failed {len(bad)} {bad[:3]}")
    return out


# ---------------------------------------------------------------- one place
def agreed(src, near):
    """A low reading far from the model is a fault when it stands alone, and the air when two more stations say it."""
    v = src.get("pm25")
    return v is not None and sum(1 for x in near if abs(x - v) <= max(3.0, 0.5 * v)) >= 2


def record(p, now, cache, S, wx, ak, akfc, hist, donors, pending, count):
    rec = {k: p[k] for k in ("id", "name", "lat", "lon", "cc", "tz")}
    pol = POLICY.get(p["cc"], {})
    limits = [k for k in ("forecast", "weather", "quakes") if pol.get(k) is False]
    if limits:
        rec["limits"] = limits
    fc = akfc.get(p.get("r")) if p.get("r") else None
    if fc:
        rec["kr_fc"] = [{"d": d, **fc[d]} for d in sorted(fc)][:3]
    model = cams.series_from(cache, p["id"], now, hours=30)
    if model and pol.get("uv") is False:
        model.pop("uv", None)
    only = bool(pol.get("monitors_only"))
    obs = S.pick(p["lat"], p["lon"], only) if S else None
    if S and obs is None and "forecast" in limits and not pol.get("model_now"):
        obs = S.pick(p["lat"], p["lon"], only, radius_km=FAR_KM)
    calib = obs.pop("calib", None) if obs else None
    near = obs.pop("near", []) if obs else []
    damp = False
    if model and obs:
        calib_ok = pol.get("calib_fit", True)
        src = obs if obs.get("fit_ok", True) else (calib if calib_ok else None)
        up = undamped(src, wx, model, cache, p["id"])
        if up:
            count["damp"] = count.get("damp", 0) + 1
            damp, src, near = src is obs, up, []
        if src:
            ratios = ratios_at_reading(model, src, cache, p["id"])
            if suspect(src, ratios) and not agreed(src, near):
                count["suspect"] = count.get("suspect", 0) + 1
                if src is obs or damp:
                    obs, damp = None, False
            else:
                bias.add(hist, p["id"], src["at"], ratios, now)
                fit_model(model, src, ratios, bias.steady(hist, p["id"], now))
                model["fit_by"] = {k: src.get(k) for k in ("station", "provider", "dist_km")}
                donors.append((p, model))
        elif calib_ok:
            pending.append((p, model))
    now_only = None
    if "forecast" in limits:
        if model and pol.get("model_now") and model.get("pm25"):
            now_only = {"pm25": model["pm25"][:1], "pm10": (model.get("pm10") or [None])[:1], "t0": model["t0"]}
        model = None
    air = choose_air(model or now_only, obs, damp=damp)
    if ak and air and air.get("src") == "station" and is_airkorea(air.get("provider")):
        count["official"] = count.get("official", 0) + official(air, ak.get(air.get("station")), now)
    cross = cross_sources(air, cache, p["id"], calib, pol, limits)
    if cross:
        rec["cross"] = cross
    if wx is not None:
        wx = {k: v for k, v in wx.items() if k not in ("verify", "call")}
        uv = (model or {}).get("uv") or []
        wx["uvmax"] = None if pol.get("uv") is False else max(uv) if uv else (None if "forecast" in limits else wx.get("uvmax_clear"))
    rec.update(air=air, model=model, wx=wx)
    return rec


def sensor_check(pairs):
    """One line for status.json: how the AirGradient sensors beside official monitors read this hour, as published and
    after sources.damp_value. When the second number leaves 1 for long, the line in sources.py needs fitting again."""
    mid = lambda x: sorted(x)[len(x) // 2] if x else None  # noqa: E731
    low, low2, rest = [], [], []
    for r in pairs:
        if r[6] != "AirGradient" or r[11] is None or r[4] < 1:
            continue
        up = sources.damp_value({"pm25": r[8], "provider": r[6]}, r[11])
        (low if up else rest).append(r[8] / r[4])
        if up:
            low2.append(up / r[4])
    show = lambda x: "-" if not x else f"x{mid(x):.2f}"  # noqa: E731
    return f"sensors beside monitors: {len(low)} low in damp air read {show(low)}, corrected {show(low2)}; {len(rest)} others {show(rest)}"


def side_by_side(S, recs, now, reach_km=5.0, fresh_h=3.0):
    """Reference monitors and the low-cost sensors within reach at about the same hour, with the humidity and
    temperature of the closest place. What a correction of the sensors is measured with."""
    grid = {}
    for r in recs:
        if (r.get("wx") or {}).get("hum") is not None:
            grid.setdefault((math.floor(r["lat"]), math.floor(r["lon"])), []).append(r)

    def read(loc, d):
        rows = S.vals.get(loc["id"])
        return rows and sources._reading({"results": rows}, loc, {x["id"]: x["parameter"] for x in loc["sensors"]}, d, now, fresh_h, fresh_h)

    out = []
    for loc in list(S.locs.values()):
        if not loc["isMonitor"]:
            continue
        a = read(loc, 0.0)
        if not a:
            continue
        la, lo = loc["coordinates"]["latitude"], loc["coordinates"]["longitude"]
        by = [r for i in (-1, 0, 1) for j in (-1, 0, 1) for r in grid.get((math.floor(la) + i, math.floor(lo) + j), ())]
        w = min(by, key=lambda r: haversine_km(la, lo, r["lat"], r["lon"]), default=None)
        for d, near in S.near(la, lo, reach_km):
            b = None if near["isMonitor"] else read(near, d)
            if b:
                out.append([w["cc"] if w else "", a["provider"], round(la, 3), round(lo, 3), a["pm25"], a["at"], b["provider"], near["id"], b["pm25"], b["at"],
                            round(d, 1), w["wx"]["hum"] if w else None, w["wx"]["temp"] if w else None])
    return out


def attribution(recs):
    used, providers = set(), set()
    for r in recs:
        if r["model"]:
            used.add("cams")
        a = r["air"] or {}
        st = a if a.get("src") == "station" else a.get("ref")
        prov = [(st or {}).get("provider"), ((r["model"] or {}).get("fit_by") or {}).get("provider")]
        for x in prov + [x.get("provider") for x in (r.get("cross") or []) if x.get("kind") != "model"]:
            if not x:
                continue
            if agencies.key_of(x):  # read at the agency itself, not through OpenAQ
                used.add(agencies.key_of(x))
                continue
            used.add("openaq")
            low = x.lower()
            used.update(k for k, hit in (("airkorea", is_airkorea(x)), ("airnow", "airnow" in low),
                                         ("eea", "eea" in low or "european environment" in low), ("cpcb", low == "cpcb"),
                                         ("moenv", low == "taiwan moenv"), ("hkepd", low == "hong kong epd")) if hit)
            providers.add(x)
        if r["wx"]:
            used.add(r["wx"]["src"])
            if (r["wx"].get("verify") or {}).get("n"):
                used.add("asos")
        if r.get("rad"):
            used.add("khnp")
        if r.get("pollen"):
            used.add("kma_pollen" if r["pollen"].get("by") == "KMA" else "pollen")
        if r.get("polkr"):
            used.add("kma_pollen")
        if r.get("uv_by"):
            used.add("kma_uv")
        if r.get("polcal"):
            used.add("kafun")
    names = [] if all(r["cc"] == "KR" for r in recs) else ["Place names: GeoNames (geonames.org, CC BY 4.0)"]
    return [t for k, t in {**ATTR, **ATTR2}.items() if k in used] + [f"Station data: {p} via OpenAQ" for p in sorted(providers)] + names


def v1_records(ccs):
    """The cities of v1: this run's files, else the published ones (a test run without build.py)."""
    out = {}
    for cc in ccs:
        j = load(Path("site/v1/c") / f"{cc}.json", None)
        if j is None and os.environ.get("V1_FROM_LIVE"):
            try:
                j = get_json(f"{LIVE}/c/{cc}.json", tries=2, pause=1.0)
            except Exception:  # noqa: BLE001
                j = None
        for r in (j or {}).get("cities", []):
            out[r["id"]] = r
    return out


def main():
    t_start = time.time()
    now = utcnow()
    places = json.loads(Path("places.json").read_text(encoding="utf-8"))
    ids = {p["id"] for p in places}
    notes, count = [], {}
    cache = cams.load_cache()
    if not cache or len(set(cache.get("cities", {})) & ids) < len(ids):  # a test run, or the first after new places
        cache, _ = cams.refresh(places, now, log=print)
    v1 = v1_records(sorted({p["cc"] for p in places if p.get("v1")}))
    pollen_job = pollen.start(now, places, log=notes.append)  # runs beside the rest, read at the end
    kr_key, oa_key = os.environ.get("DATA_GO_KR_KEY"), os.environ.get("OPENAQ_API_KEY")
    S = None
    if oa_key:
        try:
            S = Stations(oa_key, now, log=notes.append).load()
        except Exception as e:  # noqa: BLE001
            notes.append(f"stations: {clean(e)[:200]} (no OpenAQ in this run)")
    if S is None:
        S = Stations(oa_key or "", now, log=notes.append)
    try:
        agencies.add_to(S, places, now, log=notes.append)
    except Exception as e:  # noqa: BLE001
        notes.append(f"official: {clean(e)[:200]}")
    ak = akfc = {}
    if kr_key:
        for name, f in (("now", lambda: sources.airkorea_now(kr_key)), ("forecast", lambda: sources.airkorea_forecast(kr_key, now))):
            try:
                got = f()
                ak, akfc = (got, akfc) if name == "now" else (ak, got)
            except Exception as e:  # noqa: BLE001
                notes.append(f"airkorea {name}: {clean(e)[:120]}")
    print(f"air ready {time.time() - t_start:.0f}s")

    todo = [p for p in places if p["id"] not in v1]
    allowed = [p for p in todo if POLICY.get(p["cc"], {}).get("weather") is not False]
    met, kma = load(MET_STORE, {}), load(KMA_STORE, {})
    for k in [k for k in met if k not in ids]:
        del met[k]
    parent = {"서울": "seoul", "부산": "busan", "대구": "daegu", "인천": "incheon", "광주": "gwangju", "대전": "daejeon", "울산": "ulsan"}
    wx = {}
    kr = [p for p in allowed if p["cc"] == "KR"]
    for p in kr:  # a district of a big city: the city's own forecast (12 km at most), not one more request
        if p.get("r") in parent and (v1.get(parent[p["r"]]) or {}).get("wx"):
            wx[p["id"]] = v1[parent[p["r"]]]["wx"]
    if kr_key:
        wx.update({k: v for k, v in kma_all([p for p in kr if p["id"] not in wx], now, kma, kr_key, notes).items() if v})
    print(f"kma {time.time() - t_start:.0f}s")
    jp = [p for p in allowed if p["cc"] == "JP"]
    if jp:
        try:
            wx.update(jma_all(jp, now, notes))
        except Exception as e:  # noqa: BLE001
            notes.append(f"jma: {clean(e)[:160]}")
    print(f"jma {time.time() - t_start:.0f}s")
    rest = [p for p in allowed if p["id"] not in wx and not (POLICY.get(p["cc"], {}).get("wx_only")) and p["cc"] != "JP"]
    wx.update({k: v for k, v in met_all(rest, now, met, notes).items() if v})
    print(f"met {time.time() - t_start:.0f}s")
    kept, memo = 0, {}
    for p in allowed:  # the service did not answer: the last published weather of this place, for three hours
        if p["id"] in wx or p["cc"] not in ("KR", "JP"):
            continue
        g = (p["cc"], p["k"])
        if g not in memo:
            try:
                memo[g] = {r["id"]: r.get("wx") for r in get_json(f"{LIVE2}/c/{g[0]}/{g[1]}.json", tries=1).get("cities", [])}
            except Exception:  # noqa: BLE001
                memo[g] = {}
        w = memo[g].get(p["id"])
        if w and w.get("at") and (now - parse_iso(w["at"])).total_seconds() <= KEEP_WX_H * 3600:
            wx[p["id"]] = w
            kept += 1
    if kept:
        notes.append(f"weather kept from the last run at {kept} places")

    hist, donors, pending, recs = load(BIAS_STORE, {}), [], [], {}
    for p in places:
        r = v1.get(p["id"])
        if r is not None and p["cc"] in agencies.COUNTRIES:  # v1 names no agency of these countries: the air is chosen again
            try:
                new = record(p, now, cache, S, r.get("wx"), ak, akfc, hist, donors, pending, count)
                if agencies.key_of((new.get("air") or {}).get("provider")):
                    r = {**r, **new, "wx": r.get("wx")}
            except Exception as e:  # noqa: BLE001
                notes.append(f"{p['id']}: {clean(e)[:120]}")
        if r is None:
            try:
                r = record(p, now, cache, S, wx.get(p["id"]), ak, akfc, hist, donors, pending, count)
            except Exception as e:  # noqa: BLE001
                notes.append(f"{p['id']}: {clean(e)[:120]}")
                continue
        recs[p["id"]] = r
    for q in places:  # v1's fitted cities can lend their steady ratio too
        r = v1.get(q["id"])
        if r and (r.get("model") or {}).get("steady_f"):
            donors.append((q, r["model"]))
    quiet = []
    borrow_fits(pending, donors, quiet)
    notes.append(f"fitted {len(donors)}, borrowed {len(pending) - len(quiet)}, raw model {len(quiet)}")

    try:  # the UV index of Korea as the KMA issues it; the cities of v1 have it from build.py
        uvt = kma_uv.table(kr_key, now, log=notes.append) if kr_key else None
        home = [p for p in places if p["cc"] == "KR"]
        n_uv = sum(1 for p in home if p["id"] in recs and (recs[p["id"]].get("uv_by") or (uvt and kma_uv.put(recs[p["id"]], uvt, now, home))))
        notes.append(f"kma uv {uvt['base'] if uvt else 'none'} at {n_uv} of {len(home)} Korean places")
    except Exception as e:  # noqa: BLE001
        notes.append(f"kma uv: {clean(e)[:140]}")

    try:
        air_pollen = pollen.finish(pollen_job, places, log=notes.append)
    except Exception as e:  # noqa: BLE001
        air_pollen = None
        notes.append(f"pollen: {clean(e)[:160]}")
    kr_pollen, home, with_pollen, kr_rows = None, [p for p in places if p["cc"] == "KR"], 0, {}
    try:
        kr_pollen = kma_pollen.table(kr_key, now, log=notes.append) if kr_key else None
    except Exception as e:  # noqa: BLE001
        notes.append(f"kma pollen: {clean(e)[:140]}")
    for p in places:
        r = recs.get(p["id"])
        have = r and (kma_pollen.today(kr_pollen, p, now, home) if p["cc"] == "KR" else pollen.today(air_pollen, p, now, r.get("limits") or ()))
        if have:
            recs[p["id"]] = {**r, "pollen": have}
            with_pollen += 1
            if p["cc"] == "KR":
                kr_rows[p["id"]] = have["l"]
    try:  # Japan: the pollen year as counted, with this year's last count while the season runs
        home = [p for p in places if p["cc"] == "JP" and p["id"] in recs]
        try:
            points = jma_points(now)["points"] if home else []
        except Exception as e:  # noqa: BLE001
            points = []
            notes.append(f"jma points: {clean(e)[:90]}")
        last, n_cal = kafun.counts(now, log=notes.append) if home else {}, 0
        for p in home:
            b = kafun.block(p, now, points, last)
            if b:
                recs[p["id"]] = {**recs[p["id"]], "polcal": b}
                n_cal += 1
        notes.append(f"kafun: the pollen year at {n_cal} of {len(home)} Japanese places")
    except Exception as e:  # noqa: BLE001
        notes.append(f"kafun: {clean(e)[:140]}")
    try:  # Korea: the pollen year as the KMA's index had it in the last ten years
        n_kr = 0
        for p in places:
            year = kma_pollen.usual(p["id"]) if p["cc"] == "KR" and p["id"] in recs else None
            if year:
                recs[p["id"]] = {**recs[p["id"]], "polkr": year}
                n_kr += 1
        notes.append(f"pollen year at {n_kr} Korean places")
    except Exception as e:  # noqa: BLE001
        notes.append(f"pollen year: {clean(e)[:140]}")

    groups = {}
    for p in places:
        if p["id"] in recs:
            groups.setdefault((p["cc"], p["k"]), []).append(recs[p["id"]])
    size = 0
    for (cc, k), rows in groups.items():
        f = SITE2 / "c" / cc / f"{k}.json"
        write(f, {"v": 2, "generated": iso(now), "cc": cc, "k": k, "attr": attribution(rows), "cities": rows})
        size += f.stat().st_size
    for path, obj in ((MET_STORE, met), (KMA_STORE, kma), (BIAS_STORE, bias.prune(hist, now))):
        write(path, obj)
    src = {}
    by_cc = {}
    for r in recs.values():
        s = (r.get("air") or {}).get("src") or "none"
        src[s] = src.get(s, 0) + 1
        c = by_cc.setdefault(r["cc"], [0, 0, 0])
        c[0] += 1
        c[1] += s == "station"
        c[2] += bool(r.get("wx"))
    pairs = []
    if S:
        try:
            pairs = side_by_side(S, recs.values(), now)
            notes.append(sensor_check(pairs))
        except Exception as e:  # noqa: BLE001
            notes.append(f"sensors beside monitors: {clean(e)[:120]}")
    if kr_pollen:  # the web pollen calendar of Korea reads this one file in season
        write(SITE2 / "kr_pollen.json", kma_pollen.sheet(kr_pollen, kr_rows, now))
    status = {"v": 2, "generated": iso(now), "places": len(recs), "files": len(groups), "bytes": size, "air": src,
              "weather": sum(1 for r in recs.values() if r.get("wx")), "pollen": with_pollen, "count": count, "seconds": round(time.time() - t_start),
              "by_cc": by_cc, "notes": notes[:40]}
    write(SITE2 / "status.json", status)
    if S and os.environ.get("V2_DEBUG"):  # test runs: how far the closest living station is, and who runs them
        write(SITE2 / "near.json", {p["id"]: round(min((d for d, _ in S.near(p["lat"], p["lon"], 120.0)), default=999), 1) for p in places})
        who = {}
        for l in S.locs.values():
            who[l["provider"]["name"]] = who.get(l["provider"]["name"], 0) + 1
        write(SITE2 / "who.json", {"usable": who, "skipped": sources.UNLISTED, "held": sources.HELD, "all": S.census})
        write(SITE2 / "pairs.json", pairs)
    if os.environ.get("V2_DEBUG") and kr_key and kma_uv.STORE.exists():  # test runs: which areas the KMA lists
        write(SITE2 / "uv_areas.json", {k: v[5] for k, v in sorted(load(kma_uv.STORE, {}).get("areas", {}).items())})
    print(json.dumps(status, ensure_ascii=False))
    if len(recs) < 0.9 * len(places):
        sys.exit("too few places")
    # the workflow puts this copy back when a later run fails, so that v2 never disappears from the site
    shutil.rmtree(Path("cache/v2_site"), ignore_errors=True)
    shutil.copytree(SITE2, Path("cache/v2_site"))


if __name__ == "__main__":
    main()
