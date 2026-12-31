"""Offline checks of places.py: the stored weather reads the same, Japan's areas, the policy gates, a whole run."""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from pipeline import build, cams, places, sources  # noqa: E402
from pipeline.common import iso, utcnow  # noqa: E402
import test_uv  # noqa: E402,F401  the workflows run this file; the UV checks go along with it
import test_jma  # noqa: E402,F401  and those of the Japanese forecast

H = dt.timedelta(hours=1)
now = utcnow()
top = now.replace(minute=0, second=0, microsecond=0)


def met(shift=0):
    ts = []
    for h in list(range(-2, 60)) + list(range(60, 200, 6)):
        t = top + h * H
        d = {"instant": {"details": {"air_temperature": 10 + (h + shift) % 7, "relative_humidity": 50 + h % 9, "wind_speed": 2.5, "cloud_area_fraction": 9.0}}}
        if h < 60:
            d["instant"]["details"]["ultraviolet_index_clear_sky"] = max(0, 5 - abs(h % 24 - 12)) / 1.0
            d["next_1_hours"] = {"summary": {"symbol_code": "lightrain" if h % 5 == 0 else "cloudy"}, "details": {"precipitation_amount": 0.4 if h % 5 == 0 else 0.0, "probability_of_precipitation": 40.0 + h % 3}}
        d["next_6_hours"] = {"summary": {"symbol_code": "rain"}, "details": {"precipitation_amount": 1.2, "probability_of_precipitation": 66.0}}
        ts.append({"time": iso(t), "data": d})
    return {"properties": {"timeseries": ts}}


a = sources.metno_weather(0, 0, "Europe/Berlin", j=met())
b = sources.metno_weather(0, 0, "Europe/Berlin", j=json.loads(json.dumps(places.met_unpack(places.met_pack(met(), now)))))
assert a == b, [(k, a[k], b[k]) for k in a if a[k] != b[k]]
print("met pack ok, bytes per place", len(json.dumps(places.met_pack(met(), now), separators=(",", ":"))))

# the store is used for three hours, then asked again; a failing service falls back to what is kept
calls = []
def fetch(lat, lon):  # noqa: E302
    calls.append(lat)
    if lat == 99:
        raise RuntimeError("down")
    return met()
P = [{"id": "a", "lat": 1, "lon": 1, "tz": "UTC"}, {"id": "b", "lat": 2, "lon": 2, "tz": "UTC"}, {"id": "c", "lat": 99, "lon": 2, "tz": "UTC"}]
places.time.sleep = lambda s: None
store = {"b": {"t": iso(now - 1 * H), "r": places.met_pack(met(3), now)}, "c": {"t": iso(now - 5 * H), "r": places.met_pack(met(1), now)}}
notes = []
w = places.met_all(P, now, store, notes, fetch)
assert calls.count(1) == 1 and 2 not in calls and w["b"]["temp"] is not None and w["c"] is not None, (calls, notes)
store["c"]["t"] = iso(now - 13 * H)
assert places.met_all(P, now, store, notes, fetch)["c"] is None

# Japan
places.JMA_STORE = Path(tempfile.mkdtemp()) / "jma.json"
J = {"forecast_area.json": {"130000": [{"class10": "130010", "amedas": ["44132"], "class20": "x"}, {"class10": "130020", "amedas": ["44172"], "class20": "x"}], "270000": [{"class10": "270000", "amedas": ["62078"]}]},
     "amedastable.json": {"44132": {"lat": [35, 41.5], "lon": [139, 45.0], "elems": "11111111"}, "44172": {"lat": [34, 45.0], "lon": [139, 21.7], "elems": "11111111"}, "62078": {"lat": [34, 40.9], "lon": [135, 31.1], "elems": "11111111"}, "44116": {"lat": [35, 40.0], "lon": [139, 19.0], "elems": "11110000"}}}
FC = lambda codes, st: [{"timeSeries": [{"areas": [{"area": {"code": c}, "weatherCodes": [wc], "weathers": [wt]} for c, wc, wt in codes]}, {"areas": [{"area": {"code": c}, "pops": ["10", "30", ""]} for c, _, _ in codes]}, {"areas": [{"area": {"code": s}, "temps": ["3", "12"]} for s in st]}]}]  # noqa: E731
def jf(url, params=None, **k):  # noqa: E302
    for n in J:
        if url.endswith(n):
            return J[n]
    if "/amedas/data/map/" in url:
        return {"44132": {"temp": [9.1, 0], "humidity": [40, 0], "wind": [3.0, 0]}, "44116": {"temp": [6.5, 0], "wind": [1.0, 0]}, "62078": {"temp": [None, 0]}}
    if url.endswith("130000.json"):
        return FC([("130010", "100", "晴れ"), ("130020", "300", "雨")], ["44132", "44172"])
    if url.endswith("270000.json"):
        return FC([("270000", "200", "くもり")], ["62078"])
    raise AssertionError(url)
notes = []
out = places.jma_all([{"id": "hachioji", "lat": 35.66, "lon": 139.32}, {"id": "osaka2", "lat": 34.7, "lon": 135.5}, {"id": "oshima", "lat": 34.75, "lon": 139.36}], now, notes, jf, lambda u: iso(top).replace("Z", "+00:00"))
assert out["hachioji"]["temp"] == 6.5 and out["hachioji"]["hum"] == 40.0 and out["hachioji"]["wmo"] == 0 and out["hachioji"]["tmax"] == 12.0 and out["hachioji"]["pop"] == 30, out["hachioji"]
assert out["oshima"]["wmo"] == 63 and out["osaka2"]["temp"] is None and out["osaka2"]["wmo"] == 3, out

# one record per kind of country
base = top - 6 * H
ids = ["us1", "us2", "eg1", "sa1", "kr1", "jp1"]
cache = {"base": iso(base), "times": [iso(base + h * H) for h in range(49)], "cities": {i: {"pm25": [20.0] * 49, "pm10": [40.0] * 49, "uv": [3.0] * 49} for i in ids}}
class S:  # noqa: E302,E701
    @staticmethod
    def pick(lat, lon, monitors_only=False, radius_km=25.0):
        if radius_km > 25 and lat == 7:
            return {"src": "station", "station": "遠い", "provider": "AirGradient", "dist_km": 33.0, "monitor": False, "licence": "x", "fit_ok": True, "pm25": 9.0, "at": iso(top - H), "age_h": 1.0}
        o = {1: {"src": "station", "station": "Lake", "provider": "AirNow", "dist_km": 4.0, "monitor": True, "licence": "x", "fit_ok": True, "pm25": 10.0, "pm10": 22.0, "at": iso(top - H), "age_h": 1.0},
             5: {"src": "station", "station": "중구", "provider": "Korea Air Ministry of Environment", "dist_km": 1.0, "monitor": True, "licence": "x", "fit_ok": False, "pm25": 33.0, "pm10": 60.0, "at": iso(top - H), "age_h": 1.0}}.get(lat)
        return dict(o) if o else None
W = {k: v for k, v in a.items()}
mk = lambda i, lat, cc, **k: dict(id=i, name=i, lat=lat, lon=0, cc=cc, tz="UTC", k=0, **k)  # noqa: E731
don, pen, cnt, hist = [], [], {}, {}
R = lambda p, wx=W, ak={}, fc={}: places.record(p, now, cache, S, wx, ak, fc, hist, don, pen, cnt)  # noqa: E731,B006
u = R(mk("us1", 1, "US"))
assert u["air"]["src"] == "station" and u["air"]["pm25"] == 10.0 and u["model"]["fit"] and len(u["model"]["pm25"]) == 30 and len(u["cross"]) == 2 and u["wx"]["uvmax"] == 3.0
assert R(mk("us2", 2, "US"))["air"]["src"] == "model"
e = R(mk("eg1", 3, "EG"), None)
assert e["model"] is None and e["wx"] is None and e["air"]["src"] == "model" and "forecast" in e["limits"], e
k = R(mk("kr1", 5, "KR", r="경기남부"), W, {"중구": {"at": iso(top), "pm25": 31.0, "pm10": 55.0, "o3": 1.0, "no2": 2.0, "grade": {"pm25": 2}}}, {"경기남부": {"2026-12-29": {"pm25": 2}, "2026-12-30": {"pm25": 3}}})
assert k["air"]["pm25"] == 31.0 and k["air"]["kr"] == {"pm25": 2} and "uv" not in k["model"] and k["wx"]["uvmax"] is None and len(k["kr_fc"]) == 2 and not k["model"].get("fit"), k
j = R(mk("jp1", 6, "JP"))
assert R(mk("jp2", 7, "JP"))["air"]["dist_km"] == 33.0 and R(mk("us3", 7, "US"))["air"] is None
assert j["model"] is None and j["wx"] and "uv" not in j

assert places.agreed({"pm25": 1.0}, [0.5, 2.0, 40.0]) and not places.agreed({"pm25": 1.0}, [0.5, 14.0]) and not places.agreed({"pm25": 90.0}, [12.0, 14.0, 9.0])
at = places.attribution([{"cc": "IN", "model": None, "wx": None, "air": {"src": "station", "provider": "CPCB"}}])
assert any("Central Pollution" in x for x in at) and any("GeoNames" in x for x in at), at

# a whole run on a handful of places, every service faked
PL = json.loads(Path("places.json").read_text(encoding="utf-8"))
assert len({p["id"] for p in PL}) == len(PL) and all(k in p for p in PL for k in ("id", "name", "lat", "lon", "cc", "tz", "k"))
old = {c["id"] for c in json.loads(Path("cities.json").read_text(encoding="utf-8"))}
assert old <= {p["id"] for p in PL}, "every v1 city keeps its id"
sizes = {}
for p in PL:
    sizes[(p["cc"], p["k"])] = sizes.get((p["cc"], p["k"]), 0) + 1
assert max(sizes.values()) <= 40, max(sizes.values())
tmp = Path(tempfile.mkdtemp())
os.chdir(tmp)
sub = [p for p in PL if p["cc"] in ("DE", "SG")][:30] + [p for p in PL if p["cc"] == "KR"][:40]
Path("places.json").write_text(json.dumps(sub, ensure_ascii=False), encoding="utf-8")
Path("cache").mkdir()
Path("cache/cams.json").write_text(json.dumps({**cache, "cities": {p["id"]: cache["cities"]["us1"] for p in sub}}))
Path("site/v1/c").mkdir(parents=True)
Path("site/v1/c/KR.json").write_text(json.dumps({"cities": [{"id": "seoul", "name": "Seoul", "cc": "KR", "air": None, "model": None, "wx": {"src": "KMA", "at": iso(top), "temp": 1.0, "verify": {"n": 9}}}]}))
os.environ["DATA_GO_KR_KEY"] = "x" * 9
os.environ.pop("OPENAQ_API_KEY", None)
sources.airkorea_now = lambda k: {}
sources.airkorea_forecast = lambda k, n: {}
places.met_all.__defaults__ = (lambda la, lo: met(), 4)
places.kma_all.__defaults__ = (lambda la, lo, k, st: {"src": "KMA", "at": iso(top), "temp": 2.0, "call": 1}, 3)
places.get_json = lambda *a, **k: {}
# the agencies: one German station next to Berlin (a v1 city, whose air is chosen again) and next to a place v1 does not have
berlin = next(p for p in sub if p["id"] == "berlin")
other = next(p for p in sub if p["cc"] == "DE" and p["id"] != "berlin" and abs(p["lat"] - berlin["lat"]) > 1)
Path("site/v1/c/DE.json").write_text(json.dumps({"cities": [{"id": "berlin", "name": "Berlin", "cc": "DE", "air": {"src": "model"}, "model": None, "wx": {"src": "MET Norway", "at": iso(top), "temp": 1.5}, "extra": 1}]}))
asked = []
def agencies_fake(pl, t, store, log=print, **k):  # noqa: E302
    asked.append(len(pl))
    row = lambda q, v: {"name": "Station " + q["id"], "lat": q["lat"] + 0.02, "lon": q["lon"], "v": {"pm25": [v, iso(top - 2 * H)], "pm10": [v * 2, iso(top - 2 * H)]}}  # noqa: E731
    store["uba"] = {"t": iso(t), "rows": {"1": row(berlin, 21.0), "2": row(other, 19.0)}}
    return store
places.agencies.refresh = agencies_fake
kst = (top + 9 * H)
places.kma_uv.table = lambda k, t, log=print, **kw: {"base": (kst - (kst.hour % 3) * H).strftime("%Y%m%d%H"), "areas": {"11000": [2] * 26, "11110": [4] * 26}}
places.main()
st = json.loads(Path("site/v2/status.json").read_text())
assert st["places"] == len(sub) and st["weather"] == len(sub), st
de = {r["id"]: (r, j["attr"]) for f in Path("site/v2/c/DE").glob("*.json") for j in [json.loads(f.read_text(encoding="utf-8"))] for r in j["cities"]}
for q, v in ((berlin, 21.0), (other, 19.0)):
    r, at = de[q["id"]]
    assert r["air"]["provider"] == "UBA" and r["air"]["pm25"] == v and r["model"]["fit_by"]["provider"] == "UBA" and r["wx"], r["air"]
    assert any(x.startswith("Official stations: UBA (") for x in at) and not any("OpenAQ" in x for x in at), at
assert asked == [len(sub)] and de["berlin"][0]["wx"]["temp"] == 1.5 and de["berlin"][0]["extra"] == 1 and Path("cache/official.json").exists()
g = json.loads(next(Path("site/v2/c/KR").glob("*.json")).read_text(encoding="utf-8"))
gu = [r for f in Path("site/v2/c/KR").glob("*.json") for r in json.loads(f.read_text(encoding="utf-8"))["cities"] if r["id"].startswith("kr-11")]
assert gu and all(r["wx"]["temp"] == 1.0 and "verify" not in r["wx"] for r in gu), gu[:1]
uvs = {r["id"]: r for r in gu if r.get("uv_by")}
assert uvs["kr-11110"]["wx"]["uvmax"] == 4 and set(uvs["kr-11110"]["model"]["uv"]) == {4}, uvs
assert {r["wx"]["uvmax"] for r in uvs.values()} <= {2, 4} and len(uvs) > 1, "a district the table does not hold takes the nearest one"
assert any("생활기상지수" in x for f in Path("site/v2/c/KR").glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))["attr"])
print("places ok", st["files"], "files", st["bytes"] // st["places"], "bytes a place")
