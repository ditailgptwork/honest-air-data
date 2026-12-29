"""Offline checks of official.py: each agency's answer as it looked on 2026-12-29, hours and time zones, and how the stations join the choice."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import official as o, sources, stations  # noqa: E402
from pipeline.common import iso  # noqa: E402

UTC = dt.timezone.utc
now = dt.datetime(2026, 12, 29, 1, 25, tzinfo=UTC)
places = [{"id": "berlin", "cc": "DE", "lat": 52.52, "lon": 13.405}, {"id": "warsaw", "cc": "PL", "lat": 52.23, "lon": 21.01},
          {"id": "prague", "cc": "CZ", "lat": 50.075, "lon": 14.44}, {"id": "gent", "cc": "BE", "lat": 51.05, "lon": 3.72},
          {"id": "utrecht", "cc": "NL", "lat": 52.09, "lon": 5.12}, {"id": "helsinki", "cc": "FI", "lat": 60.17, "lon": 24.94},
          {"id": "bristol", "cc": "GB", "lat": 51.45, "lon": -2.59}]

# hours: CET all year, midnight is hour 24 of the day before
assert o.uba_hour(dt.datetime(2026, 12, 28, 23, 30, tzinfo=UTC)) == ("2026-12-28", 24)
assert o.uba_hour(dt.datetime(2026, 7, 1, 10, 5, tzinfo=UTC)) == ("2026-07-01", 11)
assert o.when("2026-12-28 24:00:00", o.CET) == dt.datetime(2026, 12, 28, 23, tzinfo=UTC)
assert o.when("2026-12-29 01:00:00", o.WARSAW) == dt.datetime(2026, 12, 29, 0, tzinfo=UTC), "winter"
assert o.when("2026-07-01 12:00:00", o.WARSAW) == dt.datetime(2026, 7, 1, 10, tzinfo=UTC), "summer time"

calls = []
SENS = {"530": [("PM10", 1), ("PM2.5", 2), ("NO2", 3)], "531": [("PM10", 4)], "532": [("PM2.5", 5)]}
VAL = {1: [None, 9.6, 9.4], 2: [None, "7,1", 8.0], 5: [0.0, 6.6, 6.0]}
FMI_XML = """<x><gml:Point gml:id="point-1" srsDimension="2">
 <gml:name>Helsinki Kallio 2</gml:name>
 <gml:pos>60.18739 24.95060 </gml:pos></gml:Point>
<gmlcov:positions>
 60.18739 24.95060  1798502400
 60.18739 24.95060  1798506000
</gmlcov:positions>
<gml:doubleOrNilReasonTupleList>
 4.0 5.3 63.3 1.5
 4.5 6.0 NaN 1.7
</gml:doubleOrNilReasonTupleList>
<swe:field name="PM25_PT1H_avg" x="1"/><swe:field name="PM10_PT1H_avg"/><swe:field name="O3_PT1H_avg"/><swe:field name="NO2_PT1H_avg"/></x>"""
CSV = """idRegistration, startTime, idValueType, value
10, 2026-12-28T23:00:00Z, 8, 2.1
11, 2026-12-28T23:00:00Z, 6, 9999
12, 2026-12-28T23:00:00Z, 10, 1.0
99, 2026-12-28T23:00:00Z, 148, 2
"""


def get(url, params=None, headers=None, timeout=30, tries=3, pause=2.0):
    calls.append(url)
    p = params or {}
    if url.endswith("/air-data/v4/stations/json"):
        a = lambda i, name, to, lon, lat: [i, "DEBE0" + i, name, "Berlin", "", "2000-01-01", to, lon, lat]  # noqa: E731
        return {"data": {"21": a("21", "Berlin Neukölln_Nansenstr.", None, "13.4308", "52.4894"), "22": a("22", "closed", "2020-01-01", "13.4", "52.5")}}
    if url.endswith("/measures/json"):
        assert (p["date_from"], p["time_from"], p["date_to"], p["time_to"]) == ("2026-12-28", 21, "2026-12-29", 2), p
        if p["component"] == 9:
            return {"data": {"21": {"2026-12-28 22:00:00": [9, 2, 5, "2026-12-28 23:00:00", "1"], "2026-12-28 23:00:00": [9, 2, 6, "2026-12-28 24:00:00", "1"],
                                    "2026-12-29 00:00:00": [9, 2, None, "2026-12-29 01:00:00", "1"]}, "22": {"x": [9, 2, 50, "2026-12-29 01:00:00", "1"]}}}
        return {"data": []} if p["component"] != 1 else {"data": {"21": {"2026-12-28 23:00:00": [1, 2, 14, "2026-12-28 24:00:00", "1"]}}}
    if url.endswith("/station/findAll"):
        s = lambda i, n, la, lo: {"Identyfikator stacji": i, "Kod stacji": "x", "Nazwa stacji": n, "WGS84 φ N": la, "WGS84 λ E": lo}  # noqa: E731
        return {"@context": {}, "Lista stacji pomiarowych": [s(530, "Warszawa, Al. Niepodległości", "52.219298", "21.004724"), s(531, "b", "52.2", "21.0"),
                                                               s(532, "Warszawa, Bajkowa", "52.18", "21.17"), s(900, "far", "54.0", "18.0")], "totalPages": 1}
    if "/station/sensors/" in url:
        return {"links": {}, "Lista stanowisk pomiarowych dla podanej stacji": [{"Identyfikator stanowiska": i, "Wskaźnik - wzór": c, "Wskaźnik - kod": c} for c, i in SENS[url.rsplit("/", 1)[1]]]}
    if "/data/getData/" in url:
        return {"Lista danych pomiarowych": [{"Kod stanowiska": "x", "Data": f"2026-12-29 0{2 - h}:00:00", "Wartość": v} for h, v in enumerate(VAL[int(url.rsplit("/", 1)[1])])]}
    if url.endswith("metadata.json"):
        m = lambda i, c: {"IdRegistration": i, "ComponentCode": c}  # noqa: E731
        return {"data": {"Localities": [{"LocalityCode": "ALIB", "Name": "Praha 4-Libuš", "Localization": {"LatAsNumber": 50.0073, "LonAsNumber": 14.4459},
                                         "MeasuringPrograms": [{"Measurements": [m(10, "PM2_5"), m(11, "PM10"), m(5, "SO2")]}, {"Measurements": [m(12, "NO2")]}]}]}}
    if "sos-ukair" in url:
        x = lambda label, v, ago, at=(51.449, -2.584, "NaN"): {"station": {"properties": {"label": label}, **({"geometry": {"coordinates": list(at)}} if at else {})},  # noqa: E731
                                                                  "lastValue": {"timestamp": int((now - dt.timedelta(hours=ago)).timestamp() * 1000), "value": v}}
        pm = "-Particulate matter less than 2.5 micro m (aerosol)"
        return ([x("Bristol Temple Way" + pm, 4.245, 1.4), x("Stoke-on-Trent Centre" + pm, -99, 1.4), x("GB_SamplingFeature_missingFOI", 5.7, 1.4, None),
                 x("Closed" + pm, 8, 900)] if p["phenomenon"] == 6001 else [x("Bristol Temple Way-Nitrogen dioxide (air)", 21.4, 1.4)] if p["phenomenon"] == 8 else [])
    if "irceline" in url:
        x = lambda label, v, ago: {"station": {"properties": {"label": label}, "geometry": {"coordinates": [3.729, 51.058, "NaN"]}},  # noqa: E731
                                   "lastValue": {"timestamp": int((now - dt.timedelta(hours=ago)).timestamp() * 1000), "value": v}}
        return [x("44R701 - Gent", 6.476, 0.4), x("44XX01 - Old", 9.0, 900)] if p["phenomenon"] == 6001 else [x("44R701 - Gent", 11.0, 0.4)] if p["phenomenon"] == 5 else []
    if url.endswith("/open_api/stations"):
        return {"pagination": {"last_page": 2}, "data": [{"number": "NL10636", "location": "Utrecht"}] if p["page"] == 1 else [{"number": "NL10639", "location": "Utrecht-Constant"}]}
    if "/open_api/stations/" in url:
        n = url.rsplit("/", 1)[1]
        return {"data": {"location": {"NL10636": "Utrecht-Kardinaal de Jongweg", "NL10639": "Utrecht-Constant Erzeijstraat"}[n],
                         "geometry": {"coordinates": [5.124, 52.105] if n == "NL10636" else [52.067, 5.119]}}}
    if url.endswith("/measurements"):
        r = lambda n, v, h: {"station_number": n, "value": v, "timestamp_measured": f"2026-12-29T0{h}:00:00+00:00"}  # noqa: E731
        return {"pagination": {"last_page": 1}, "data": [r("NL10636", -1.2, 1), r("NL10636", 5.0, 0), r("NL10639", 8.68, 1), r("NL99999", 3.0, 1)] if p["formula"] == "PM25" else []}
    raise AssertionError(url)


def text(url, params=None, timeout=60, tries=2):
    calls.append(url)
    return FMI_XML if "fmi.fi" in url else CSV


def quick(read, **kw):
    return lambda now, meta, near: read(now, meta, near, get=get, text=text, **kw)


ag = {k: (*a[:3], quick(a[3], **({"pause": 0} if k in ("gios", "luchtmeetnet") else {})), a[4]) for k, a in o.AGENCIES.items()}
store, log = {}, []
o.refresh(places, now, store, log.append, ag)
R = {k: store[k]["rows"] for k in ag}
assert R["uba"] == {"21": {"name": "Berlin Neukölln Nansenstr.", "lat": 52.4894, "lon": 13.4308, "v": {"pm25": [6.0, "2026-12-28T23:00:00Z"], "pm10": [14.0, "2026-12-28T23:00:00Z"]}}}, R["uba"]
assert set(R["gios"]) == {"530", "532"} and R["gios"]["530"]["v"] == {"pm25": [7.1, "2026-12-29T00:00:00Z"], "pm10": [9.6, "2026-12-29T00:00:00Z"]}, R["gios"]
assert R["gios"]["532"]["v"] == {"pm25": [6.6, "2026-12-29T00:00:00Z"]}, "a reading of exactly 0 is a fault"
assert R["chmi"] == {"ALIB": {"name": "Praha 4-Libuš", "lat": 50.0073, "lon": 14.4459, "v": {"pm25": [2.1, "2026-12-29T00:00:00Z"], "no2": [1.0, "2026-12-29T00:00:00Z"]}}}, R["chmi"]
assert list(R["irceline"]) == ["44R701"] and R["irceline"]["44R701"]["name"] == "Gent" and R["irceline"]["44R701"]["v"]["pm25"][0] == 6.5
assert R["luchtmeetnet"]["NL10636"]["v"] == {"pm25": [5.0, "2026-12-29T00:00:00Z"]} and R["luchtmeetnet"]["NL10639"]["lat"] == 52.067, R["luchtmeetnet"]
assert R["fmi"]["60.18739,24.95060"]["name"] == "Helsinki Kallio 2" and R["fmi"]["60.18739,24.95060"]["v"] == {
    "pm25": [4.5, "2026-12-29T01:00:00Z"], "pm10": [6.0, "2026-12-29T01:00:00Z"], "o3": [63.3, "2026-12-29T00:00:00Z"], "no2": [1.7, "2026-12-29T01:00:00Z"]}, R["fmi"]
assert R["ukair"] == {"Bristol Temple Way": {"name": "Bristol Temple Way", "lat": 51.449, "lon": -2.584,
                                             "v": {"pm25": [4.2, "2026-12-29T00:01:00Z"], "no2": [21.4, "2026-12-29T00:01:00Z"]}}}, R["ukair"]
assert "FAILED" not in log[0], log

# the next run: station lists come from the store, and an agency that is down keeps its last hours
n0 = len([c for c in calls if "stations/json" in c or "findAll" in c or "metadata.json" in c or "/stations" in c])
later = now + dt.timedelta(hours=1)


def down(now, meta, near):
    raise RuntimeError("HTTP 503")


o.refresh([p for p in places if p["cc"] in ("PL", "CZ")], later, store, log.append, {**ag, "gios": (*ag["gios"][:3], down, "")})
assert len([c for c in calls if "stations/json" in c or "findAll" in c or "metadata.json" in c or "/stations" in c]) == n0, "lists asked again"
assert "gios 0 PM2.5" in log[1] and "FAILED HTTP 503" in log[1] and store["gios"]["rows"]["530"]["v"]["pm25"][0] == 7.1, log[1]
assert store["gios"]["meta"]["sens"]["530"] == {"pm25": 2, "pm10": 1}
o.refresh([places[1]], now + dt.timedelta(hours=9), store, log.append, {"gios": (*ag["gios"][:3], down, "")})
assert store["gios"]["rows"] == {}, "too old to keep"

# joining the choice: ahead of a nearer low-cost sensor, and one instrument is not counted twice
S = stations.Stations("k", now, log=lambda *a: None)


def put(i, name, prov, mon, lat, lon, v):
    S.locs[i] = {"id": i, "name": name, "isMonitor": mon, "provider": {"name": prov}, "licenses": [{"name": "CC BY 4.0"}], "_use": "fit",
                 "coordinates": {"latitude": lat, "longitude": lon}, "sensors": [{"id": i, "parameter": {"name": "pm25", "units": "µg/m³"}}]}
    S.cells.setdefault((int(lat), int(lon)), []).append(i)
    S.vals[i] = [{"sensorsId": i, "value": v, "datetime": {"utc": iso(now)}}]


put(1, "balcony", "AirGradient", False, 52.52, 13.405, 2.0)
put(2, "DEBE034", "EEA Germany", True, 52.4893, 13.4309, 6.0)
gone = S.add("uba", R["uba"], "UBA", "Data licence Germany - attribution 2.0")
got = S.pick(52.52, 13.405)
assert gone == 1 and 2 not in S.locs and got["provider"] == "UBA" and got["monitor"] and got["pm25"] == 6.0 and got["fit_ok"] and got["near"] == [2.0], got
assert got["station"] == "Berlin Neukölln Nansenstr." and got["licence"].startswith("Data licence Germany") and 2.4 < got["age_h"] < 2.5
from pipeline.places import side_by_side  # noqa: E402
pair = side_by_side(S, [{"cc": "DE", "lat": 52.5, "lon": 13.4, "wx": {"hum": 90, "temp": 3.0}}, {"cc": "PL", "lat": 52.2, "lon": 14.5, "wx": None}], now)
assert len(pair) == 1 and pair[0][:2] == ["DE", "UBA"] and pair[0][4] == 6.0 and pair[0][6:9] == ["AirGradient", 1, 2.0] and pair[0][11:] == [90, 3.0], pair

# a low AirGradient reading in damp air stands for more; nothing else is touched
from pipeline import build  # noqa: E402
from pipeline.places import sensor_check  # noqa: E402
ag1 = {"src": "station", "station": "balcony", "dist_km": 1.2, "provider": "AirGradient", "monitor": False, "fit_ok": True, "at": iso(now), "age_h": 0.2, "pm25": 1.4, "pm10": 2.0}
assert sources.damp_value(ag1, 80) == 5.0 and sources.damp_value(ag1, 80, 7.0) == 5.9
for same in ({**ag1, "monitor": True}, {**ag1, "provider": "Clarity"}, {**ag1, "pm25": 9.0}, {**ag1, "pm25": None}, None):
    assert sources.damp_value(same, 80) is None
assert sources.damp_value(ag1, 59) is None and sources.damp_value(ag1, None) is None and sources.damp_value({**ag1, "pm25": 8.9}, 95) is None
mod = {"t0": iso(now), "pm25": [7.0, 8.0], "pm10": [10.0, 11.0]}
up = build.undamped(ag1, {"hum": 80}, mod, None, "x")
assert up["pm25"] == 5.9 and "pm10" not in up and ag1["pm25"] == 1.4 and build.undamped(ag1, None, mod, None, "x") is None
build.fit_model(mod, up, build.ratios_at_reading(mod, up, None, "x"))
shown = build.choose_air(mod, ag1, damp=True)
assert shown["src"] == "fit" and abs(shown["pm25"] - 5.9) < 0.11 and shown["ref"]["pm25"] == 1.4 and shown["ref"]["station"] == "balcony", shown
assert build.choose_air(None, ag1, damp=True) is ag1 and build.choose_air(mod, ag1) is ag1
assert sensor_check(pair + [["DE", "UBA", 0, 0, 6.0, "", "AirGradient", 2, 20.0, "", 1.0, 50, 9.0]]).startswith("sensors beside monitors: 1 low in damp air read x0.33, corrected x0.8")
assert o.key_of("ČHMÚ") == "chmi" and o.key_of("AirNow") is None and set(o.ATTR) == set(o.AGENCIES)
assert all(t.startswith("Official stations: ") and " (" in t for t in o.ATTR.values()), "the share card reads the name before the bracket"
print("official ok")
