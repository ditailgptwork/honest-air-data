"""Offline checks of jma.py on the forecast the JMA issued for Tokyo on 31 December 2026 at 17 h (public data)."""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from pipeline import jma  # noqa: E402
from pipeline.common import parse_iso  # noqa: E402

T = lambda s: parse_iso(s + ":00+09:00")  # noqa: E731  Japan's clock
D = ["2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07"]
A, P = {"code": "130010"}, {"code": "44132"}
NIGHT = [
    {"reportDatetime": "2026-12-31T17:00:00+09:00", "timeSeries": [
        {"timeDefines": [D[0] + "T17:00:00+09:00", D[1] + "T00:00:00+09:00", D[2] + "T00:00:00+09:00"],
         "areas": [{"area": A, "weatherCodes": ["214", "102", "100"], "weathers": ["くもり　夜　雨", "晴れ　時々　くもり　未明　雨", "晴れ"]}]},
        {"timeDefines": [D[0] + "T18:00:00+09:00"] + [D[1] + f"T{h:02d}:00:00+09:00" for h in (0, 6, 12, 18)],
         "areas": [{"area": A, "pops": ["80", "50", "10", "10", "0"]}]},
        {"timeDefines": [D[1] + "T00:00:00+09:00", D[1] + "T09:00:00+09:00"], "areas": [{"area": P, "temps": ["4", "15"]}]}]},
    {"reportDatetime": "2026-12-31T17:00:00+09:00", "timeSeries": [
        {"timeDefines": [d + "T00:00:00+09:00" for d in D[1:]], "areas": [
            {"area": {"code": "130020"}, "weatherCodes": ["400"] * 7, "pops": ["90"] * 7},
            {"area": A, "weatherCodes": ["102", "100", "101", "101", "101", "101", "201"], "pops": ["", "10", "20", "20", "20", "20", "30"]}]},
        {"timeDefines": [d + "T00:00:00+09:00" for d in D[1:]], "areas": [
            {"area": {"code": "44172"}, "tempsMin": ["-9"] * 7, "tempsMax": ["-9"] * 7},
            {"area": P, "tempsMin": ["", "0", "2", "1", "2", "2", "2"], "tempsMax": ["", "10", "9", "10", "11", "11", "9"]}]}]}]
W3 = {"reportDateTime": "2026-12-31T17:00:00+09:00", "areaTimeSeries": {
    "timeDefines": [{"dateTime": f"{d}T{h:02d}:00:00+09:00", "duration": "PT3H"} for d, hs in ((D[0], (18, 21)), (D[1], range(0, 24, 3))) for h in hs],
    "weather": ["雨", "雨", "雨", "くもり", "晴れ", "晴れ", "くもり", "晴れ", "晴れ", "晴れ"]},
    "pointTimeSeries": {"pointNameJP": "東京", "pointNameEN": "Tokyo", "temperature": [7, 6, 5, 5, 5, 9, 14, 10, 6, 4, 2],
                        "timeDefines": [{"dateTime": f"{d}T{h:02d}:00:00+09:00"} for d, hs in ((D[0], (18, 21)), (D[1], range(0, 24, 3)), (D[2], (0,))) for h in hs]}}
# the issue of 5 h the next morning, made up: rain from 15 h, the day's highest given twice
MORN = json.loads(json.dumps(NIGHT))
MORN[0].update(reportDatetime="2027-01-01T05:00:00+09:00", timeSeries=[
    {"timeDefines": [D[1] + "T05:00:00+09:00", D[2] + "T00:00:00+09:00", D[3] + "T00:00:00+09:00"],
     "areas": [{"area": A, "weatherCodes": ["300", "450", "100"], "weathers": ["雨　夕方　から　雷を伴う", "雪", "晴れ"]}]},
    {"timeDefines": [D[1] + f"T{h:02d}:00:00+09:00" for h in (6, 12, 18)] + [D[2] + f"T{h:02d}:00:00+09:00" for h in (0, 6, 12, 18)],
     "areas": [{"area": A, "pops": ["10", "60", "80", "50", "40", "30", "20"]}]},
    {"timeDefines": [D[1] + "T09:00:00+09:00", D[1] + "T00:00:00+09:00", D[2] + "T00:00:00+09:00", D[2] + "T09:00:00+09:00"],
     "areas": [{"area": P, "temps": ["13", "13", "-1", "6"]}]}])
M3 = {"reportDateTime": "2027-01-01T05:00:00+09:00", "areaTimeSeries": {
    "timeDefines": [{"dateTime": f"{d}T{h:02d}:00:00+09:00", "duration": "PT3H"} for d, hs in ((D[1], range(6, 24, 3)), (D[2], range(0, 24, 3))) for h in hs],
    "weather": ["晴れ", "晴れ", "くもり", "雨", "雨", "雨または雪", "雪", "雪"] + ["くもり"] * 6}}
AREA = {"130000": [{"class10": "130010", "amedas": ["44132"], "class20": "x"}, {"class10": "130020", "amedas": ["44172"], "class20": "x"}]}
TABLE = {"44132": {"lat": [35, 41.5], "lon": [139, 45.0]}, "44172": {"lat": [34, 45.0], "lon": [139, 21.7]}}
asked = []


def world(fc, three, obs):
    def fetch(url, *a, **k):
        asked.append(url.rsplit("/", 1)[1])
        for name, v in (("forecast_area.json", AREA), ("amedastable.json", TABLE), ("VPFD/130010.json", three), ("forecast/130000.json", fc)):
            if url.endswith(name):
                if isinstance(v, Exception):
                    raise v
                return v
        assert "/amedas/data/map/" in url, url
        return {"44132": obs}
    return fetch


def run(at, fc, three, store, temp=5.7, hum=81, ten=0.0, hour=0.0):
    obs = {"temp": [temp, 0], "humidity": [hum, 0], "wind": [1.9, 0], "precipitation10m": [ten, 0], "precipitation1h": [hour, 0]}
    jp = jma.Japan(T(at), world(fc, three, obs), lambda u: at + ":00+09:00", store, 0)
    x = jp.at(35.68, 139.69)
    jp.save()
    return x, jp


store = Path(tempfile.mkdtemp()) / "jma.json"
# twenty past two at night: the forecast is the evening's, the rain has stopped at the gauge
x, jp = run("2027-01-01T02:20", NIGHT, W3, store)
assert x["wmo"] == 3 and x["hours"] == {"t0": "2026-12-31T17:00:00Z", "p": "1" + "0" * 21, "step": 3}, x
assert x["h3"] == {"t0": "2026-12-31T15:00:00Z", "w": "21001000", "t": [5, 5, 5, 9, 14, 10, 6, 4], "pt": ["東京", "Tokyo"]}, x["h3"]
assert x["pop6"] == {"t0": "2026-12-31T15:00:00Z", "p": [50, 10, 10, 0]} and x["pop"] == 50, x
assert [(d["d"], d["wmo"], d["pop"], d["tmin"], d["tmax"]) for d in x["days"]] == [(D[1], 1, 50, 4.0, 15.0), (D[2], 0, 10, 0.0, 10.0), (D[3], 1, 20, 2.0, 9.0)], x["days"]
assert x["feels"] == 2.8 and 11.5 < x["days"][0]["fmax"] < 12.5 and x["days"][1]["fmin"] > -5, (x["feels"], x["days"])
# the three-hourly forecast is asked for once an issue
run("2027-01-01T04:10", NIGHT, W3, store)
assert asked.count("130010.json") == 1, asked
# what a gauge says decides rain now; light rain between two tips counts while rain is forecast, not under a dry forecast
side = Path(tempfile.mkdtemp()) / "jma.json"
assert run("2027-01-01T02:20", NIGHT, W3, side, ten=0.5)[0]["wmo"] == 63 and run("2027-01-01T02:20", NIGHT, W3, side, hour=0.5)[0]["wmo"] == 63
assert run("2027-01-01T07:10", NIGHT, W3, side, hour=0.5)[0]["wmo"] == 0 and run("2027-01-01T07:10", NIGHT, W3, side, ten=0.5, temp=0.2)[0]["wmo"] == 73
# a quarter past five: a new issue whose first hours are from six on; the hours before stay as the evening had them
x, jp = run("2027-01-01T05:15", MORN, M3, store)
assert x["hours"]["t0"] == "2026-12-31T20:00:00Z" and x["hours"]["p"] == "0" + "0" * 9 + "1" * 9 + "2" * 5, x["hours"]
assert x["wmo"] == 3 and x["pop6"]["p"] == [10, 60, 80, 50, 40] and x["pop"] == 80, x
assert x["h3"]["w"] == "100122344" and x["h3"]["t0"] == "2026-12-31T18:00:00Z" and x["h3"]["t"][:2] == [5, None], x["h3"]
d = x["days"]
assert (d[0]["tmin"], d[0]["tmax"], d[0]["pop"], d[0]["wmo"]) == (4.0, 13.0, 80, 63) and (d[1]["tmin"], d[1]["tmax"], d[1]["wmo"]) == (-1.0, 6.0, 73), d
assert run("2027-01-01T19:00", MORN, M3, store, ten=1.0)[0]["wmo"] == 95
assert run("2027-01-01T19:00", MORN, M3, store, ten=1.0)[0]["days"][0]["tmax"] == 13.0
assert run("2027-01-01T22:00", MORN, M3, store, ten=0.5, temp=1.2)[0]["wmo"] == 73 and run("2027-01-02T01:00", MORN, M3, store, ten=0.5, temp=-0.5)[0]["wmo"] == 73
# the three-hourly forecast does not answer: the last one stands while it covers the hour, then the day's forecast alone
bad = RuntimeError("down")
late = json.loads(json.dumps(MORN))
late[0]["reportDatetime"] = "2027-01-01T11:00:00+09:00"
noon = Path(tempfile.mkdtemp()) / "jma.json"
run("2027-01-01T06:15", MORN, M3, noon)
x, jp = run("2027-01-01T11:05", late, bad, noon)
assert x["hours"]["p"].startswith("0000") and "1" in x["hours"]["p"] and len(jp.failed) == 1, (x, jp.failed)
x, jp = run("2027-01-01T11:05", late, bad, Path(tempfile.mkdtemp()) / "jma.json")
assert "hours" not in x and x["wmo"] == 3 and x["days"] and x["days"][0]["tmin"] is None, x
# nothing older than today is kept
run("2027-01-02T09:00", MORN, M3, store)
k = json.loads(store.read_text(encoding="utf-8"))
assert min(k["temps"]["44132"]) == D[2] and min(k["areas"]["130010"]["w"]) >= D[2] + "T06", k["areas"]
assert [jma.day_code(c) for c in ("100", "102", "205", "214", "209", "303", "350", "406", "304")] == [0, 1, 71, 3, 45, 73, 95, 73, 63]
assert jma.thunder("雨　夕方　から　雷を伴う") and not jma.thunder("雨　所により　夜　雷を伴い　激しく　降る") and not jma.thunder("晴れ")
# a town on a border: its own prefecture's area, not the nearer point across it
places = {p["id"] for p in json.loads((ROOT / "places.json").read_text(encoding="utf-8")) if p["cc"] == "JP"}
assert places == set(jma.PREF) and jma.PREF["kashiwa"] == "12" and jma.PREF["tokyo"] == "13" and all(1 <= int(v) <= 47 for v in jma.PREF.values())
assert dt.timedelta(hours=1) == jma.H
print("jma ok")
