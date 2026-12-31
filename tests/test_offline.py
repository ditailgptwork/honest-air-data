"""Offline checks: CAMS extraction and interpolation with a synthetic grid."""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import cams  # noqa: E402
from pipeline.sources import kma_grid  # noqa: E402

base = dt.datetime(2026, 11, 3, 12, tzinfo=dt.timezone.utc)
lat = np.arange(90, -90.01, -0.4)
lon = np.arange(0, 360, 0.4)
step = np.array([np.timedelta64(h, "h") for h in range(0, 49, 3)])
shape = (len(step), len(lat), len(lon))
grid = np.fromfunction(lambda s, i, j: (s + 1) * 1e-9, shape)
ds = xr.Dataset({"pm2p5": (("step", "latitude", "longitude"), grid),
                 "pm10": (("step", "latitude", "longitude"), grid * 2),
                 "uvbed": (("step", "latitude", "longitude"), np.full(shape, 0.1))},
                coords={"step": step, "latitude": lat, "longitude": lon})
cities = [{"id": "seoul", "lat": 37.57, "lon": 126.98}, {"id": "la", "lat": 34.05, "lon": -118.24}]
c = cams.extract(ds, cities, base)
assert c["cities"]["seoul"]["pm25"][0] == 1.0 and c["cities"]["la"]["pm10"][2] == 6.0
assert c["cities"]["seoul"]["uv"][0] == 4.0
now = base + dt.timedelta(hours=4, minutes=20)
s = cams.series_from(c, "seoul", now)
assert s["t0"] == "2026-11-03T16:00:00Z" and len(s["pm25"]) == 24 and abs(s["pm25"][0] - 2.333) < 0.06, s["pm25"][:3]
assert cams.expected_base(dt.datetime(2026, 11, 4, 9, tzinfo=dt.timezone.utc)).hour == 12
assert cams.expected_base(dt.datetime(2026, 11, 4, 11, tzinfo=dt.timezone.utc)).day == 4
assert kma_grid(37.57, 126.98) == (60, 127)

# Fitting: flat model 100/200, a reading of 30 taken 4 h before the current hour.
import math  # noqa: E402

from pipeline import bias, build, sources  # noqa: E402
from pipeline.common import iso, utcnow  # noqa: E402

H = dt.timedelta(hours=1)
flat = {"base": iso(base), "times": [iso(base + h * H) for h in range(49)],
        "cities": {"x": {"pm25": [100.0] * 49, "pm10": [200.0] * 49, "uv": [0.0] * 49}}}
now = base + 10.5 * H
m = cams.series_from(flat, "x", now)
assert m["t0"] == iso(base + 10 * H)
assert abs(cams.value_at(flat, "x", "pm25", base + 6 * H) - 100) < 1e-9
assert cams.value_at(flat, "x", "pm25", base - H) is None
obs = {"src": "station", "pm25": 30.0, "at": iso(base + 6 * H), "age_h": 4.5, "station": "s", "monitor": True}
ratios = build.ratios_at_reading(m, obs, flat, "x")
assert ratios == {"pm25": 0.3}, ratios
build.fit_model(m, obs, ratios)  # no history: half of the log ratio is taken as steady
l0 = math.log(0.3)
ls = 0.5 * l0
f = lambda lag: math.exp(ls + (l0 - ls) * math.exp(-lag / 12))  # noqa: E731
assert m["fit"] and m["fit_f"] == {"pm25": 0.3, "pm10": 0.3} and m["steady_f"]["pm25"] == round(math.exp(ls), 2)
assert m["pm25"][0] == round(100 * f(4), 1) and m["pm10"][0] == round(200 * f(4), 1), (m["pm25"][0], m["pm10"][0])
assert m["pm25"][23] == round(100 * f(27), 1) and m["pm25"][23] < 100 * math.exp(ls) * 1.05
m2 = cams.series_from(flat, "x", now)
build.fit_model(m2, obs, ratios, {"pm25": 0.3})  # a steady 0.3 keeps the whole day near the reading
assert all(abs(x - 30) < 0.11 for x in m2["pm25"]), m2["pm25"][:3]
air = build.choose_air(m, obs)
assert air["src"] == "fit" and air["pm25"] == m["pm25"][0] and air["ref"]["station"] == "s"
assert build.choose_air(m, dict(obs, age_h=1.0))["src"] == "station"
assert build.choose_air(None, obs)["src"] == "station"  # no model: show the reading with its time
assert build.choose_air(m, None)["src"] == "model"
assert build.suspect({"monitor": False, "pm25": 0.5}, {"pm25": 0.04})        # Lagos: near zero
assert build.suspect({"monitor": False, "pm25": 1.5}, {"pm25": 0.1})         # Sao Paulo
assert not build.suspect({"monitor": False, "pm25": 50.2}, {"pm25": 0.19})   # Beijing: model bias
assert not build.suspect({"monitor": True, "pm25": 0.5}, {"pm25": 0.04})     # monitors are trusted
assert build.suspect({"monitor": False, "pm25": 400}, {"pm25": 9})

assert build.is_airkorea("Korea Air Ministry of Environment") and build.is_airkorea("AirKorea")
assert not build.is_airkorea("AirNow") and not build.is_airkorea(None)

ak = dict(obs, provider="Korea Air Ministry of Environment", fit_ok=False, age_h=4.5)
assert build.choose_air(m, ak)["src"] == "station"  # no-derivatives reading: shown as is, never mixed in
assert sources.no_deriv("Korea Air Ministry of Environment") and not sources.no_deriv("AirGradient")
pend = [({"id": "a", "cc": "KR", "lat": 36.99, "lon": 127.93}, {"pm25": [100.0, 100.0], "pm10": [200.0, 200.0]}),
        ({"id": "far", "cc": "KR", "lat": 33.50, "lon": 126.53}, {"pm25": [100.0], "pm10": [200.0]})]
don = [({"id": "b", "cc": "KR", "lat": 37.57, "lon": 126.98}, {"steady_f": {"pm25": 0.3}})]
notes = []
build.borrow_fits(pend, don, notes)
assert pend[0][1]["pm25"] == [30.0, 30.0] and pend[0][1]["pm10"] == [60.0, 60.0] and pend[0][1]["fit_by"]["city"] == "b"
assert pend[1][1]["pm25"] == [100.0] and "fit" not in pend[1][1] and notes and "far" in notes[0]

# History: one row per reading time, median of the last 48 h once there are 6 rows.
hist = {}
for h in range(8):
    bias.add(hist, "x", iso(base + h * H), {"pm25": 0.3}, now)
bias.add(hist, "x", iso(base + 7 * H), {"pm25": 0.5}, now)
assert len(hist["x"]["pm25"]) == 8
assert abs(bias.steady(hist, "x", now)["pm25"] - 0.3) < 1e-9
assert bias.steady({"x": {"pm25": [[iso(base), 0.3]]}}, "x", now) == {}
assert bias.prune({"x": {"pm25": [[iso(base - 100 * H), 0.3]]}}, now) == {}


# Station choice: monitors first, then a fresh reading, then distance; a PM reading of 0 is skipped.
def fake_get_json(url, params=None, headers=None, **kw):
    t = utcnow()
    spec = fake_get_json.spec  # id -> (monitor, age_h, lat, pm25)
    if url.endswith("/locations"):
        return {"results": [{"id": i, "name": f"loc{i}", "isMonitor": mon,
                             "provider": {"name": getattr(fake_get_json, "prov", {}).get(i, "AirNow")},
                             "licenses": [{"id": 2 if "Korea" in getattr(fake_get_json, "prov", {}).get(i, "") else 1,
                                           "name": "KOGL Type 3" if "Korea" in getattr(fake_get_json, "prov", {}).get(i, "")
                                           else "CC BY 4.0"}],
                             "coordinates": {"latitude": la, "longitude": 126.98},
                             "datetimeLast": {"utc": iso(t - age * H)},
                             "sensors": [{"id": i * 10 + 1, "parameter": {"name": "pm25", "units": "µg/m³"}},
                                         {"id": i * 10 + 2, "parameter": {"name": "o3", "units": "ppm"}}]}
                            for i, (mon, age, la, v) in spec.items()]}
    i = int(url.rstrip("/").split("/")[-2])
    mon, age, la, v = spec[i]
    return {"results": [{"sensorsId": i * 10 + 1, "value": v, "datetime": {"utc": iso(t - age * H)}},
                        {"sensorsId": i * 10 + 2, "value": 0.03, "datetime": {"utc": iso(t - age * H)}}]}


sources.get_json = fake_get_json
sources.LICENCES.update({1: {"name": "CC BY 4.0", "commercial": True, "modify": True, "share_alike": False},
                         2: {"name": "KOGL Type 3", "commercial": True, "modify": False, "share_alike": False},
                         3: {"name": "CC BY-NC 4.0", "commercial": False, "modify": True, "share_alike": False},
                         4: {"name": "CC BY-SA 4.0", "commercial": True, "modify": True, "share_alike": True}})
lu = sources.licence_use
assert lu({"licenses": []}) is None and lu({"licenses": [{"id": 3, "name": "CC BY-NC 4.0"}]}) is None
assert lu({"licenses": [{"id": 9, "name": "SINAICA terms"}]}) is None  # not described by OpenAQ
sources.LICENCES[5] = {"name": "Términos de uso SINAICA", "commercial": True, "modify": True, "share_alike": False}
assert lu({"licenses": [{"id": 5, "name": "Términos de uso SINAICA"}]}) is None  # custom terms: held back
sources.LICENCES[6] = {"name": "Korea Open Government License Type 3", "commercial": True, "modify": False, "share_alike": False}
assert lu({"licenses": [{"id": 6, "name": "Korea Open Government License Type 3"}]}) == "show"
assert lu({"licenses": [], "provider": {"name": "Korea Air Ministry of Environment"}}) == "show"  # checked at data.go.kr
sources.LICENCES[7] = {"name": "政府標準利用規約（第2.0版） (Government Standard Terms of Use v2.0)", "commercial": True,
                       "modify": True, "share_alike": False}
assert lu({"licenses": [{"id": 7, "name": "政府標準利用規約（第2.0版） (Government Standard Terms of Use v2.0)"}]}) == "fit"
assert lu({"licenses": [{"id": 4, "name": "CC BY-SA 4.0"}]}) == "show" and lu({"licenses": [{"id": 1, "name": "CC BY 4.0"}]}) == "fit"
assert lu({"licenses": [{"id": 1, "name": "CC BY 4.0"}], "provider": {"name": "AirKorea"}}) == "show"
q = lambda: sources.openaq_nearest(37.57, 126.98, "k", pause=0)  # noqa: E731
fake_get_json.spec = {1: (True, 4, 37.57, 12.0), 2: (True, 1, 37.70, 15.0)}
assert q()["station"] == "loc2"  # both monitors: the fresh one wins over the closer old one
fake_get_json.spec = {1: (True, 4, 37.57, 12.0), 2: (False, 1, 37.58, 15.0)}
r = q()
assert r["station"] == "loc1" and r["monitor"] and 3.9 < r["age_h"] < 4.1 and r["o3"] == 58.9, r
fake_get_json.spec = {1: (True, 1, 37.57, 0.0), 2: (False, 1, 37.60, 15.0)}
assert q()["station"] == "loc2"  # loc1 reads 0, so the next station is asked
fake_get_json.spec = {}
assert q() is None
fake_get_json.prov = {1: "Korea Air Ministry of Environment", 2: "AirGradient"}
fake_get_json.spec = {1: (True, 1, 37.57, 29.0), 2: (False, 1, 37.60, 12.0)}
r = q()
assert r["station"] == "loc1" and r["calib"]["station"] == "loc2" and r["calib"]["provider"] == "AirGradient", r
# Only networks named in the store description are used (2026-12-19): an unlisted one is skipped, the next listed one wins.
assert sources.listed("AirNow") and sources.listed("European Environment Agency") and sources.listed("EPA Ghana")
assert not sources.listed("Hawanama") and not sources.listed("IQAir") and not sources.listed("") and not sources.listed(None)
fake_get_json.prov = {1: "Hawanama", 2: "Clarity"}
fake_get_json.spec = {1: (True, 1, 37.57, 20.0), 2: (False, 1, 37.60, 12.0)}
sources.UNLISTED.clear()
r = q()
assert r["station"] == "loc2" and r["provider"] == "Clarity" and sources.UNLISTED.get("Hawanama") == 1, (r, sources.UNLISTED)
fake_get_json.prov = {1: "Hawanama"}
fake_get_json.spec = {1: (True, 1, 37.57, 20.0)}
assert q() is None  # nothing listed nearby -> the model is used and the app says so
fake_get_json.prov = {}
# CAMS refresh: nothing to do when the run is current; fetch the same run again for new cities.
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402

tmp = Path(tempfile.mkdtemp())
cams.CACHE = tmp / "cams.json"
cams.CACHE.write_text(json.dumps(dict(flat, base=iso(base))), encoding="utf-8")
calls = []
cams.fetch_grib = lambda b, out, step=1, timeout=1800: (calls.append(iso(b)), Path(out).write_text("g"))
cams.open_grib = lambda path: ds
os.environ.setdefault("ADS_API_KEY", "offline-test-key")
late = base + 11 * H  # 23 UTC: the 12 UTC run is the one to have
one = [{"id": "x", "lat": 37.57, "lon": 126.98}]
c1, upd = cams.refresh(one, late, workdir=tmp, log=lambda *a: None)
assert not upd and calls == []
c2, upd = cams.refresh(one + [{"id": "seoul", "lat": 37.57, "lon": 126.98}], late, workdir=tmp, log=lambda *a: None)
assert upd and calls == [iso(base)] and "seoul" in c2["cities"] and c2["base"] == iso(base), (calls, c2.get("base"))
# Ledger: one snapshot per local 6-hour slot; errors only from later readings of the same station.
from pipeline import ledger  # noqa: E402

led = {}
city = {"id": "x", "tz": "Asia/Seoul"}
mdl = {"t0": iso(base + 10 * H), "pm25": [20.0] * 24, "pm10": [40.0] * 24,
       "fit_f": {"pm25": 0.3}, "steady_f": {"pm25": 0.5}}
src = {"at": iso(base + 9 * H), "station": "s", "pm25": 21.0, "pm10": 40.0}
t_run = base + 10 * H + dt.timedelta(minutes=5)  # 07:05 KST
assert ledger.slot(t_run, "Asia/Seoul") == "2026-11-04/1"
assert ledger.snapshot(led, city, mdl, src, iso(base), t_run)
assert not ledger.snapshot(led, city, mdl, src, iso(base), t_run + H)  # same slot: written once
r = led["x"][0]
assert r["t0"] == ledger._hours(base + 10 * H) and r["to"] == ledger._hours(base + 9 * H) and r["lag"] == 1.0
assert r["b"] == ledger._hours(base) and len(r["e25"]) == 24 and r["st"] == "s"
later = {"at": iso(base + 13 * H), "station": "s", "pm25": 30.0, "pm10": 40.0}
assert ledger.verify(led, "x", later, t_run + 3 * H) == 2
assert r["e25"][3] == round(100 * math.log(30 / 20)) and r["e10"][3] == 0
assert ledger.verify(led, "x", later, t_run + 3 * H) == 0                       # filled once
assert ledger.verify(led, "x", dict(later, station="other"), t_run + 3 * H) == 0  # another station
assert ledger.verify(led, "x", src, t_run) == 0                                 # the fitted reading is no test
assert ledger.verify(led, "x", dict(later, at=iso(base + 40 * H)), t_run) == 0  # beyond 24 h
assert ledger.snapshot(led, city, mdl, src, iso(base), t_run + 6 * H) and len(led["x"]) == 2
st = ledger.stats(led, "site")
assert st == {"from": "site", "cities": 1, "snapshots": 2, "errors_pm25": 1}, st
assert ledger.prune(led, t_run + dt.timedelta(days=ledger.KEEP_D + 2)) == {}
# Loading: a missing file starts a new ledger; an unreadable site falls back to the cached copy.
import json as _json  # noqa: E402
import tempfile  # noqa: E402

def _fail(msg):
    def f(*a, **k):
        raise RuntimeError(msg)
    return f

real = ledger.get_json
ledger.get_json = _fail("HTTP 404: not found")
assert ledger.load(fallback=Path("does-not-exist.json")) == ({}, "new")
with tempfile.TemporaryDirectory() as d:
    fb = Path(d) / "ledger.json"
    fb.write_text(_json.dumps(ledger.payload({"x": [{"t0": 1}]}, base)), encoding="utf-8")
    ledger.get_json = _fail("timed out")
    assert ledger.load(fallback=fb) == ({"x": [{"t0": 1}]}, "cache")
    assert ledger.load(fallback=Path(d) / "none.json") == ({}, "lost")
ledger.get_json = real

# AirKorea: KST hours (24:00 = next day), grades only for the hour shown, a newer hour replaces the OpenAQ copy.
from pipeline.common import clean, parse_iso  # noqa: E402

assert sources.airkorea_time("2026-11-10 20:00") == "2026-11-10T11:00:00Z"
assert sources.airkorea_time("2026-11-10 24:00") == "2026-11-10T15:00:00Z"
items = [{"stationName": "중구", "dataTime": "2026-11-10 20:00", "pm25Value": "18", "pm10Value": "24",
          "o3Value": "0.021", "no2Value": "-", "pm25Grade1h": "2", "pm10Grade1h": "1"},
         {"stationName": "점검", "dataTime": "2026-11-10 20:00", "pm25Value": "-", "pm10Value": "-", "pm25Grade1h": None},
         {"stationName": "", "dataTime": "2026-11-10 20:00"}, {"stationName": "x", "dataTime": None}]
sources.get_text = lambda url, params=None, **kw: _json.dumps(
    {"response": {"header": {"resultCode": "00"}, "body": {"items": items}}})
akr = sources.airkorea_now("k", tries=1)
assert set(akr) == {"중구", "점검"}, akr
assert akr["중구"]["grade"] == {"pm25": 2, "pm10": 1} and akr["중구"]["o3"] == 41.2 and akr["중구"]["no2"] is None
assert "grade" not in akr["점검"] and akr["점검"]["pm25"] is None
t_ak = parse_iso("2026-11-10T11:30:00Z")
a1 = {"src": "station", "station": "중구", "at": "2026-11-10T11:00:00Z", "pm25": 17.0, "pm10": 24.0}
assert build.official(a1, akr["중구"], t_ak) and a1["kr"] == {"pm25": 2, "pm10": 1} and a1["pm25"] == 18.0
a2 = {"src": "station", "station": "중구", "at": "2026-11-10T10:00:00Z", "pm25": 30.0, "pm10": 40.0, "age_h": 1.5}
assert build.official(a2, akr["중구"], t_ak) and a2["at"] == "2026-11-10T11:00:00Z" and a2["age_h"] == 0.5
assert a2["pm25"] == 18.0 and a2["o3"] == 41.2
a3 = {"src": "station", "station": "중구", "at": "2026-11-10T12:00:00Z", "pm25": 30.0, "pm10": 40.0}
assert not build.official(a3, akr["중구"], t_ak) and "kr" not in a3 and a3["pm25"] == 30.0  # older: OpenAQ stays
a4 = {"src": "station", "station": "점검", "at": "2026-11-10T11:00:00Z", "pm25": 9.0, "pm10": 20.0}
assert not build.official(a4, akr["점검"], t_ak) and a4["pm25"] == 9.0 and "kr" not in a4
assert not build.official(a4, None, t_ak)
sources.get_text = lambda url, params=None, **kw: ("<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg>"
    "<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>")
try:
    sources.airkorea_now("k", tries=1)
    raise AssertionError("no error")
except RuntimeError as e:
    assert "SERVICE_KEY_IS_NOT_REGISTERED_ERROR" in str(e), e
# Keys never reach notes, even percent-encoded inside a URL.
os.environ["DATA_GO_KR_KEY"] = "abc+def/ghi=="
msg = clean("Max retries exceeded with url: /x?serviceKey=abc%2Bdef%2Fghi%3D%3D&pageNo=1 (abc+def/ghi==)")
assert "abc" not in msg and "pageNo=1" in msg, msg
assert "SERVICE_KEY" in clean("SERVICE_KEY_IS_NOT_REGISTERED_ERROR")

# 0.7.1: AirKorea's PM forecast as issued: the latest issue per date, today on, its own grade words only
import json as _json  # noqa: E402


def _fake_fc(url, params=None, **kw):
    if params.get("searchDate") == "2026-11-30":
        items = [{"informCode": "PM10", "informData": "2026-12-01", "dataTime": "2026-11-30 23시 발표",
                  "informGrade": "서울 : 보통,충북 : 나쁨,제주 : 좋음"},
                 {"informCode": "PM25", "informData": "2026-12-01", "dataTime": "2026-11-30 23시 발표",
                  "informGrade": "서울 : 나쁨,충북 : 좋음"},
                 {"informCode": "PM25", "informData": "2026-11-30", "dataTime": "2026-11-30 17시 발표",
                  "informGrade": "서울 : 나쁨"}]
    else:
        items = [{"informCode": "PM25", "informData": "2026-12-01", "dataTime": "2026-12-01 05시 발표",
                  "informGrade": "서울 : 좋음,충북 : 매우나쁨,경기북부 : 보통"},
                 {"informCode": "O3", "informData": "2026-12-01", "dataTime": "2026-12-01 05시 발표",
                  "informGrade": "서울 : 좋음"},
                 {"informCode": "PM10", "informData": "2026-12-02", "dataTime": "2026-12-01 05시 발표",
                  "informGrade": "서울 : 예보없음,충북 : 보통"}]
    return _json.dumps({"response": {"header": {"resultCode": "00"}, "body": {"items": items}}}, ensure_ascii=False)


sources.get_text = _fake_fc
fc = sources.airkorea_forecast("k", dt.datetime(2026, 11, 30, 19, 30, tzinfo=dt.timezone.utc))  # 04:30 KST
assert fc["서울"] == {"2026-12-01": {"pm10": 2, "pm25": 1}}, fc["서울"]  # 05 h beats 23 h; "예보없음" left out
assert fc["충북"] == {"2026-12-01": {"pm10": 3, "pm25": 4}, "2026-12-02": {"pm10": 2}}, fc["충북"]
assert fc["제주"] == {"2026-12-01": {"pm10": 1}} and fc["경기북부"] == {"2026-12-01": {"pm25": 2}}
assert all(d >= "2026-12-01" for r in fc.values() for d in r)  # yesterday's own date is gone
assert set(sources.KR_FC_REGION.values()) <= {"서울", "부산", "인천", "대구", "대전", "광주", "울산", "세종", "경기남부",
                                               "경기북부", "충북", "충남", "전북", "전남", "경북", "경남", "영서", "영동", "제주"}
assert sources.ak_issue("2026-12-01 17시 발표").astimezone(dt.timezone.utc).hour == 8 and sources.ak_issue("") is None
cities_kr = [c["id"] for c in _json.loads(Path(__file__).resolve().parents[1].joinpath("cities.json").read_text(encoding="utf-8"))
             if c["cc"] == "KR"]
assert all(i in sources.KR_FC_REGION for i in cities_kr), [i for i in cities_kr if i not in sources.KR_FC_REGION]

# 0.7.2: rain or snow by the hour, one character each, from the source's own forecast
def _met(h, sym, mm=None):
    d = {"time": (dt.datetime(2026, 12, 1, 5, tzinfo=dt.timezone.utc) + dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "data": {"next_1_hours": {"summary": {"symbol_code": sym}, "details": {"precipitation_amount": mm}}}}
    return d


assert sources.met_pcode(_met(0, "lightsnowshowers_day")) == "2" and sources.met_pcode(_met(0, "rainandthunder")) == "1"
assert sources.met_pcode(_met(0, "cloudy", 0.2)) == "1" and sources.met_pcode(_met(0, "partlycloudy_night", 0.0)) == "0"
mh = sources.met_hours([_met(0, "cloudy"), _met(1, "lightrain"), _met(2, "heavysnow"), _met(4, "rain")])  # gap at 3
assert mh == {"t0": "2026-12-01T05:00:00Z", "p": "012"}, mh
assert sources.kma_pcode({"PTY": "3"}) == "2" and sources.kma_pcode({"PTY": "4"}) == "1" and sources.kma_pcode({}) == "0"
fc_k = {"202612011400": {"PTY": "0"}, "202612011500": {"PTY": "1"}, "202612011600": {"PTY": "3"}}
assert sources.kma_hours(fc_k, sorted(fc_k)) == {"t0": "2026-12-01T05:00:00Z", "p": "012"}  # 14 h KST = 05 h UTC
assert sources.kma_hours({}, []) is None
# 2027-01: with each hour's own chance, in tens, where the source gives one
assert [sources.chance_code(v) for v in (None, 0, 9.9, 30, 95.2, 100)] == ["-", "0", "0", "3", "9", "A"]
fc_c = {"202612011400": {"PTY": "0", "POP": "30"}, "202612011500": {"PTY": "1", "POP": "100"}, "202612011600": {"PTY": "0"}}
assert sources.kma_hours(fc_c, sorted(fc_c)) == {"t0": "2026-12-01T05:00:00Z", "p": "010", "c": "3A-"}
met_c = [_met(0, "cloudy"), _met(1, "lightrain")]
met_c[0]["data"]["next_1_hours"]["details"]["probability_of_precipitation"] = 43.7
assert sources.met_hours(met_c)["c"] == "4-"
# 2027-01: the weather by the hour, sky and whole degrees
assert [sources.sky_code(v) for v in (None, 0, 1, 2, 3, 45, 51, 63, 66, 73, 80, 85, 95, 99)] == list("-005162234" "2477")
fc_w = {"202612011400": {"PTY": "0", "SKY": "1", "TMP": "-3", "POP": "0"}, "202612011500": {"PTY": "0", "SKY": "3", "TMP": "0", "POP": "20"},
        "202612011600": {"PTY": "2", "SKY": "4", "TMP": "1", "POP": "60"}, "202612011700": {"PTY": "0", "SKY": "4"}}
assert sources.kma_hours(fc_w, sorted(fc_w)) == {"t0": "2026-12-01T05:00:00Z", "p": "0010", "c": "026-", "w": "0531", "t": [-3, 0, 1, None]}
met_w = [_met(0, "clearsky_night"), _met(1, "partlycloudy_day"), _met(2, "lightsleet"), _met(3, "rainandthunder"), _met(4, "fog")]
for i, x in enumerate(met_w):
    x["data"]["instant"] = {"details": {"air_temperature": -1.5 + i}}
assert sources.met_hours(met_w) == {"t0": "2026-12-01T05:00:00Z", "p": "00110", "w": "05376", "t": [-1, 0, 1, 2, 3]}

# forecast scoring (rainbook): the KMA's call for tomorrow 06-21 h, written once from 18 h, set beside ASOS
from pipeline import rainbook  # noqa: E402
from pipeline.common import parse_iso  # noqa: E402
fc_c = {f"20261204{h:02d}00": {"PTY": "0", "POP": "20"} for h in range(24)}
fc_c["202612041500"] = {"PTY": "1", "POP": "70"}
kst_c = dt.datetime(2026, 12, 3, 18, 10)
assert sources.kma_call(fc_c, kst_c) == {"d": "2026-12-04", "fc": 1, "pop": 70}
fc_c["202612041500"] = {"PTY": "0", "POP": "30"}
assert sources.kma_call(fc_c, kst_c) == {"d": "2026-12-04", "fc": 0, "pop": 30}
del fc_c["202612040700"]
assert sources.kma_call(fc_c, kst_c) is None  # an hour missing: no call
bk = {}
t17 = dt.datetime(2026, 12, 3, 8, 5, tzinfo=dt.timezone.utc)   # 17:05 KST
t18 = dt.datetime(2026, 12, 3, 9, 5, tzinfo=dt.timezone.utc)   # 18:05 KST
t19 = dt.datetime(2026, 12, 3, 10, 5, tzinfo=dt.timezone.utc)  # 19:05 KST
call = {"d": "2026-12-04", "fc": 1, "pop": 70}
assert not rainbook.snap(bk, "seoul", call, t17) and bk == {}
assert rainbook.snap(bk, "seoul", call, t18)
assert not rainbook.snap(bk, "seoul", {"d": "2026-12-04", "fc": 0, "pop": 10}, t19)  # the first call stays
assert not rainbook.snap(bk, "seoul", {"d": "2026-12-05", "fc": 0, "pop": 10}, t19)  # not tomorrow: ignored
assert bk["seoul"]["days"]["2026-12-04"]["fc"] == 1
v0 = rainbook.verify(bk, "seoul", t19)
assert v0["n"] == 0 and v0["next"] == {"d": "2026-12-04", "fc": 1, "pop": 70}, v0
calls = []


def fake(key, stn, d):
    calls.append((stn, d))
    return {"ob": 1, "mm": 2.5, "stn": "서울", "n": 16}


bk["seongnam"] = {"days": {"2026-12-04": {"fc": 0, "pop": 20, "at": "x"}}}  # same station as Seoul
t_next = dt.datetime(2026, 12, 5, 0, 30, tzinfo=dt.timezone.utc)  # 09:30 KST on the 5th
rainbook.observe(bk, "k", t19, fetch=fake)
assert calls == []  # the day is not over: no measurement yet
note = rainbook.observe(bk, "k", t_next, fetch=fake)
assert calls == [(108, "2026-12-04")] and bk["seoul"]["days"]["2026-12-04"]["ob"] == 1, (calls, note)
assert bk["seongnam"]["days"]["2026-12-04"]["ob"] == 1  # one call per station and day
v = rainbook.verify(bk, "seoul", t_next)
assert v["n"] == 1 and v["said"] == 1 and v["came"] == 1 and v["last"]["d"] == "2026-12-04" and "next" not in v, v
vs = rainbook.verify(bk, "seongnam", t_next)
assert vs["said"] == 0 and vs["quiet"] == 1 and vs["dry"] == 0, vs


def nodata(key, stn, d):
    raise rainbook.NoData()


bk2 = {"busan": {"days": {"2026-12-04": {"fc": 0, "pop": 10, "at": "x"}}}}
rainbook.observe(bk2, "k", t_next, fetch=nodata)
e2 = bk2["busan"]["days"]["2026-12-04"]
assert e2["tries"] == 1 and e2.get("ob") is None and parse_iso(e2["next"]) > t_next
calls.clear()
rainbook.observe(bk2, "k", t_next + dt.timedelta(hours=1), fetch=fake)
assert calls == []  # asked again only after RETRY_H
rainbook.observe(bk2, "k", t_next + dt.timedelta(hours=4), fetch=fake)
assert calls == [(159, "2026-12-04")] and "next" not in bk2["busan"]["days"]["2026-12-04"]
ja = {"response": {"header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"}, "body": {"items": {"item": [
    {"tm": f"2026-12-04 {h:02d}", "stnId": "108", "stnNm": "서울", "rn": "0.5" if h == 15 else ""} for h in range(6, 22)]}}}}
assert rainbook.parse_asos(ja) == {"ob": 1, "mm": 0.5, "stn": "서울", "n": 16}
ja["response"]["body"]["items"]["item"][9]["rn"] = ""
assert rainbook.parse_asos(ja)["ob"] == 0
ja["response"]["header"]["resultCode"] = "03"
try:
    rainbook.parse_asos(ja)
    raise AssertionError("NO_DATA should wait")
except rainbook.NoData:
    pass
old = {"jeju": {"days": {"2026-10-01": {"fc": 1, "ob": 1}}}}
assert rainbook.prune(old, t_next) == {}
assert set(rainbook.STN) >= {"seoul", "cheongju", "jeju"} and len(rainbook.STN) == 28

# radiation near the plants (radiation.py): which cities, reading an undocumented answer, the area's own range
from pipeline import radiation  # noqa: E402
assert radiation.nearest({"cc": "KR", "lat": 35.18, "lon": 129.08})[0] == "KR"  # Busan -> Kori, about 24 km
assert radiation.nearest({"cc": "KR", "lat": 35.54, "lon": 129.31})[0] in ("SU", "WS")  # Ulsan
assert radiation.nearest({"cc": "KR", "lat": 37.57, "lon": 126.98}) is None  # Seoul
assert radiation.nearest({"cc": "JP", "lat": 35.32, "lon": 129.29}) is None
xml_u = ("<response><header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header><body><items>"
         + "".join("<item><genName>KR</genName><expl>고리 감시소 %d</expl><value>%.3f</value><time>2026-12-04 09:%02d</time>"
                   "<lat>35.3%d</lat><lon>129.2%d</lon><no>%d</no></item>" % (i, 0.09 + i * 0.01, i, i, i, i) for i in range(1, 6))
         + "</items></body></response>")
rows_u = radiation.items(xml_u)
f_u = radiation.detect(rows_u)
assert f_u == {"dose": "value", "unit": "uSv/h", "name": "expl", "time": "time"}, f_u
s_u = radiation.summary(rows_u, f_u, dt.datetime(2026, 12, 4, 1, 0, tzinfo=dt.timezone.utc))
assert s_u["usv"] == 0.12 and s_u["posts"] == 5 and s_u["at"] == "2026-12-04T00:05:00Z", s_u
xml_n = ("<response><header><resultCode>00</resultCode></header><body><items>"
         + "".join("<item><postNm>P%d</postNm><doseRate>%d</doseRate></item>" % (i, 95 + i) for i in range(5))
         + "</items></body></response>")
f_n = radiation.detect(radiation.items(xml_n))
assert f_n["dose"] == "doseRate" and f_n["unit"] == "nSv/h", f_n
assert radiation.summary(radiation.items(xml_n), f_n, dt.datetime(2026, 12, 4, tzinfo=dt.timezone.utc))["usv"] == 0.097
assert radiation.detect([{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]) is None  # nothing that reads as a dose
# the documented answer (portal Swagger 2026-12-04): item expl, name, time, value (uSv/h); a dead post and a unit in the text
rows_d = [{"expl": "환경방사선 감시기", "name": "고리 %d" % i, "time": "2026-12-04 10:5%d" % i, "value": v}
          for i, v in enumerate(("0.101", "0.113 μSv/h", "", "0.098", "0.120"))]
f_d = radiation.detect(rows_d)
assert f_d == {"dose": "value", "unit": "uSv/h", "name": "name", "time": "time"}, f_d
s_d = radiation.summary(rows_d, f_d, dt.datetime(2026, 12, 4, 3, 0, tzinfo=dt.timezone.utc))
assert s_d["usv"] == 0.107 and s_d["posts"] == 4 and s_d["at"] == "2026-12-04T01:54:00Z", s_d
assert radiation.detect([{"value": "104"}, {"value": "98"}])["unit"] == "nSv/h"  # a value in nSv/h is converted
calls_r = []


def fake_get_text(url, params, timeout=None):
    calls_r.append((url.rsplit("/", 1)[-1], "numOfRows" in params))
    if not url.endswith("/getradiorate"):
        raise RuntimeError("HTTP 404")
    return ("<response><header><resultCode>00</resultCode></header><body><items>"
            "<item><expl>x</expl><name>A</name><time>2026-12-04 10:00</time><value>0.1</value></item>"
            "</items></body></response>")


real_get_text, radiation.get_text = radiation.get_text, fake_get_text
meta_r = {}
assert radiation.fetch("k", "KR", meta_r)[0]["value"] == "0.1" and meta_r == {"path": "/getradiorate", "paged": True}
assert calls_r == [("getradiorate", True)], calls_r  # the documented path answers first, with paging
radiation.get_text = real_get_text
try:
    radiation.items("<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>30</returnReasonCode>"
                    "<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>")
    raise AssertionError("a gateway error should raise")
except RuntimeError:
    pass
book_r = {}
now_r = dt.datetime(2026, 12, 4, 1, 0, tzinfo=dt.timezone.utc)
cities_r = [{"id": "busan", "cc": "KR", "lat": 35.18, "lon": 129.08}, {"id": "seoul", "cc": "KR", "lat": 37.57, "lon": 126.98}]
got_r, raw_r, note_r = radiation.refresh(book_r, "k", cities_r, now_r, fetcher=lambda k, c: rows_u)
assert set(got_r) == {"KR"} and "KR" in raw_r and "5 posts" in note_r, (got_r, note_r)
v_r = radiation.for_city(cities_r[0], got_r, book_r, now_r)
assert v_r["plant"] == "고리" and v_r["plant_en"] == "Kori" and v_r["usv"] == 0.12 and "lo" not in v_r, v_r
for d in (1, 2, 3):  # three days in our record -> the area's own range
    book_r["KR"][(now_r - dt.timedelta(days=d)).strftime("%Y-%m-%dT%H")] = 0.10 + d / 100
v_r = radiation.for_city(cities_r[0], got_r, book_r, now_r)
assert v_r["lo"] == 0.11 and v_r["hi"] == 0.13, v_r
assert radiation.for_city(cities_r[1], got_r, book_r, now_r) is None
assert "KR" in radiation.prune(book_r, now_r) and radiation.prune({"KR": {"2026-10-01T00": 0.1}}, now_r) == {}

# A weather service that is down: its own last answer, while the observation is at most 3 h old.
from pipeline.build import kept_weather  # noqa: E402

now_w = dt.datetime(2026, 12, 27, 9, 0, tzinfo=dt.timezone.utc)
live_w = {"cities": [
    {"id": "seoul", "wx": {"src": "KMA", "at": "2026-12-27T07:00:00Z", "temp": 5.0, "verify": {"n": 12}}},
    {"id": "busan", "wx": {"src": "KMA", "at": "2026-12-27T05:00:00Z", "temp": 9.0}},
    {"id": "tokyo", "wx": {"src": "MET Norway", "at": "2026-12-27T08:00:00Z", "temp": 9.0}}, {"id": "jeju"}]}
asked_w = []


def fetch_w(url, params=None, **kw):
    asked_w.append(url)
    return live_w


memo_w = {}
assert kept_weather("KR", "seoul", "kma", now_w, memo_w, fetch_w) == {"src": "KMA", "at": "2026-12-27T07:00:00Z", "temp": 5.0}
assert kept_weather("KR", "busan", "kma", now_w, memo_w, fetch_w) is None  # 4 h old
assert kept_weather("KR", "jeju", "kma", now_w, memo_w, fetch_w) is None
assert kept_weather("KR", "tokyo", "jma", now_w, memo_w, fetch_w) is None  # not that service's own answer
assert len(asked_w) == 1 and asked_w[0].endswith("/c/KR.json"), asked_w


def broken_w(url, params=None, **kw):
    raise RuntimeError("down")


assert kept_weather("JP", "tokyo", "jma", now_w, {}, broken_w) is None

print("offline tests ok")
