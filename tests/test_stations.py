"""Offline checks of stations.py: paging, the licence and network gates, the order of choice."""
import datetime as dt
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import sources, stations  # noqa: E402
from pipeline.common import iso  # noqa: E402

now = dt.datetime(2026, 12, 29, 0, 30, tzinfo=dt.timezone.utc)
H = lambda h: iso(now - dt.timedelta(hours=h))  # noqa: E731


def loc(i, lat, lon, prov, monitor, lic, last=1.0, name=None, gases=False):
    s = [{"id": i * 10, "parameter": {"name": "pm25", "units": "µg/m³"}}, {"id": i * 10 + 1, "parameter": {"name": "pm10", "units": "µg/m³"}}]
    if gases:
        s.append({"id": i * 10 + 2, "parameter": {"name": "o3", "units": "ppm"}})
    return {"id": i, "name": name or f"st{i}", "provider": {"name": prov}, "isMonitor": monitor, "licenses": [{"id": lic, "name": "x"}] if lic else [],
            "coordinates": {"latitude": lat, "longitude": lon}, "sensors": s + [{"id": i * 10 + 3, "parameter": {"name": "so2", "units": "ppm"}}],
            "datetimeLast": {"utc": H(last)}}


L = [loc(1, 48.14, 11.58, "EEA", True, 1, name="München/Stachus", gases=True),   # official, 1 h old
     loc(2, 48.137, 11.575, "AirGradient", False, 1),                              # nearer, low-cost
     loc(3, 48.13, 11.57, "Some Unlisted Net", True, 1),                          # network not in the store text
     loc(4, 48.15, 11.60, "EEA", True, 2),                                         # non-commercial licence
     loc(5, 37.57, 126.98, "Korea Air Ministry of Environment", True, None, name="중구"),
     loc(6, 37.60, 127.00, "AirGradient", False, 1),
     loc(7, 10.0, 179.95, "EEA", True, 1),                                         # across the date line
     loc(8, 52.0, 5.0, "EEA", True, 1, last=24 * 30)]                              # silent for a month
L += [loc(9, 28.61, 77.21, "CPCB", True, None, name="ITO, Delhi - CPCB"), loc(10, 25.03, 121.56, "Taiwan", True, None, name="中山"), loc(11, 22.3, 114.17, "Hong Kong", True, None, name="Mong Kok"),
      loc(12, 13.7, 100.5, "Air4Thai", True, None)]
L += [loc(100 + i, -50.0, -60.0 + i * 0.001, "EEA", True, 1) for i in range(1100)]   # a second page
V = {2: [(1, 10, 21.04, 1.0), (2, 20, 8.0, 0.2), (3, 30, 5.0, 0.1), (4, 40, 6.0, 0.1), (5, 50, 33.0, 1.0), (6, 60, 29.0, 0.5), (7, 70, 12.0, 0.5), (1, 10, 0.0, 9.0), (9, 90, 210.0, 1.0), (10, 100, 12.0, 1.0), (11, 110, 20.0, 1.0), (12, 120, 9.0, 1.0)],
     1: [(1, 11, 30.0, 1.0), (5, 51, 60.0, 5.0)], 10: [(1, 12, 0.03, 1.0)], 3: []}
seen = []


def fake(url, params=None, headers=None, timeout=30):
    seen.append((url, params))
    p = params or {}
    if url.endswith("/licenses"):
        return {"results": [{"id": 1, "name": "CC BY 4.0", "commercialUseAllowed": True, "modificationAllowed": True},
                            {"id": 2, "name": "CC BY-NC 4.0", "commercialUseAllowed": False}]}
    if url.endswith("/parameters"):
        return {"results": [{"id": 1, "name": "pm10"}, {"id": 2, "name": "pm25"}, {"id": 3, "name": "o3"}, {"id": 10, "name": "o3"}, {"id": 9, "name": "so2"}]}
    if url.endswith("/locations"):
        a = (p["page"] - 1) * p["limit"]
        return {"results": L[a:a + p["limit"]]}
    pid = int(url.split("/parameters/")[1].split("/")[0])
    return {"results": [{"locationsId": a, "sensorsId": b, "value": v, "datetime": {"utc": H(h)}} for a, b, v, h in V.get(pid, [])] if p["page"] == 1 else []}


sources.LICENCES.clear()
sources.get_json = fake
stations.META = Path(tempfile.mkdtemp()) / "stations.json"
S = stations.Stations("k", now, fetch=fake, pause=0, log=lambda *a: None).load()
assert sum(1 for u, _ in seen if u.endswith("/locations")) == 2, "two pages of locations"
assert 3 not in S.locs and 4 not in S.locs and 8 not in S.locs
m = S.pick(48.137, 11.575)
assert m["station"] == "München/Stachus" and m["monitor"] and m["pm25"] == 21.0 and m["pm10"] == 30.0 and m["o3"] == 58.9 and m["fit_ok"], m
assert "calib" not in m and 0.3 < m["dist_km"] < 0.8
k = S.pick(37.57, 126.98)
assert k["station"] == "중구" and not k["fit_ok"] and k["calib"]["station"] == "st6" and "pm10" not in k, k  # its PM10 is 5 h old
assert S.pick(37.57, 126.98, monitors_only=True).get("calib") is None
assert S.pick(10.0, -179.95)["station"] == "st7"
assert S.pick(0.0, 0.0) is None
d, t, h = S.pick(28.6, 77.2), S.pick(25.0, 121.5), S.pick(22.3, 114.2)
assert d["provider"] == "CPCB" and d["fit_ok"] and d["licence"] == "GODL-India", d
assert t["provider"] == "Taiwan MOENV" and t["fit_ok"] and h["provider"] == "Hong Kong EPD" and not h["fit_ok"], (t, h)
assert S.pick(13.7, 100.5) is None, "a network whose terms nobody read stays out"
assert not sources.listed("CPCB"), "v1 does not change"
assert m["near"] == [8.0]
n = len(seen)
S2 = stations.Stations("k", now + dt.timedelta(hours=1), fetch=fake, pause=0, log=lambda *a: None).load()
assert not any(u.endswith("/locations") for u, _ in seen[n:]), "the list is read once a day"
c = lambda v, mon=False, km=1.0: ((0 if mon else 1, 0, km), {"pm25": v, "monitor": mon})  # noqa: E731
v = lambda cs: [r["pm25"] for _, r in stations.Stations.off_the_floor(cs)]  # noqa: E731
assert v([c(0.2), c(2.9), c(3.5), c(3.1)]) == [2.9, 3.5, 3.1, 0.2], "a sensor on the floor among neighbours that read more"
assert v([c(0.2), c(0.6), c(0.9), c(4.0)]) == [0.2, 0.6, 0.9, 4.0], "clean air: most of them read next to nothing"
assert v([c(0.3), c(1.2), c(1.4)]) == [0.3, 1.2, 1.4] and v([c(0.2), c(9.0)]) == [0.2, 9.0], "one neighbour is not enough"
assert v([c(0.4, True), c(5.0), c(6.0)]) == [0.4, 5.0, 6.0], "a reference monitor stays"
print("stations ok", S.calls, "calls")
