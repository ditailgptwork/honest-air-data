"""Offline checks of cwa.py on made-up files in the shape of the CWA's own (F-D0047-093: one zip, two files a county)."""
import datetime as dt
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from pipeline import build, cwa  # noqa: E402
from pipeline.common import parse_iso  # noqa: E402

T = lambda s: parse_iso(s + ":00+08:00")  # noqa: E731  Taiwan's clock
H = dt.timedelta(hours=1)
stamp = lambda t: t.astimezone(cwa.TST).isoformat()  # noqa: E731


def element(name, rows):
    return f"<WeatherElement><ElementName>{name}</ElementName>" + "".join(rows) + "</WeatherElement>"


def point(t, tag, v):
    return f"<Time><DataTime>{stamp(t)}</DataTime><ElementValue><{tag}>{v}</{tag}></ElementValue></Time>"


def span(t, h, **v):
    return f"<Time><StartTime>{stamp(t)}</StartTime><EndTime>{stamp(t + h * H)}</EndTime><ElementValue>" + "".join(f"<{k}>{x}</{k}>" for k, x in v.items()) + "</ElementValue></Time>"


def county(issued, places):
    body = "".join(f"<Location><LocationName>{n}</LocationName><Geocode>1</Geocode><Latitude>{la}</Latitude><Longitude>{lo}</Longitude>{''.join(el)}</Location>" for n, la, lo, el in places)
    return (f'<cwaopendata xmlns="{cwa.NS["c"]}"><Dataset><DatasetInfo><IssueTime>{stamp(issued)}</IssueTime></DatasetInfo>'
            f"<Locations>{body}</Locations></Dataset></cwaopendata>")


def issue(issued, first, words, pops, temp, day_words):
    """An issue whose first three hours start at [first]; temp(t) by the hour for 36 h, then every three hours."""
    hours = [first + i * H for i in range(36)] + [first + i * H for i in range(36, 72, 3)]
    near = [element("溫度", [point(t, "Temperature", temp(t)) for t in hours]), element("體感溫度", [point(t, "ApparentTemperature", temp(t) - 2) for t in hours]),
            element("相對濕度", [point(t, "RelativeHumidity", 80) for t in hours]),
            element("3小時降雨機率", [span(first + 3 * i * H, 3, ProbabilityOfPrecipitation=p) for i, p in enumerate(pops)]),
            element("天氣現象", [span(first + 3 * i * H, 3, Weather=w, WeatherCode="01") for i, w in enumerate(words)])]
    far = [element("溫度", [point(t, "Temperature", 99) for t in hours])] + near[1:]
    week = [element("天氣現象", [span(t, 12, Weather=w, WeatherCode="01") for t, w, _ in day_words]),
            element("紫外線指數", [span(t, 12, UVIndex=u, UVExposureLevel="x") for t, _, u in day_words if u is not None])]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("63_72hr_CH.xml", county(issued, [("信義區", 25.035, 121.559, near), ("北投區", 25.13, 121.50, far)]))
        z.writestr("63_Weekday_CH.xml", county(issued, [("信義區", 25.035, 121.559, week), ("北投區", 25.13, 121.50, [])]))
        z.writestr("TAIWAN_72hr_CH.xml", "not read")
        z.writestr("TAIWAN_Weekday_CH.xml", "not read")
    return buf.getvalue()


# the words
assert [cwa.wmo(x) for x in ("晴", "晴時多雲", "多雲時晴", "多雲", "多雲時陰", "陰時多雲", "陰", "陰天")] == [0, 1, 2, 2, 3, 3, 3, 3]
assert [cwa.wmo(x) for x in ("短暫雨", "多雲時陰短暫雨", "午後短暫雷陣雨", "陰有雨或雪", "下雪", "有霧", "晴晨霧", "", None)] == [63, 63, 95, 66, 73, 45, 0, None, None]
assert (cwa.wmo("多雲午後局部短暫雷陣雨"), cwa.wmo("多雲午後局部短暫雷陣雨", sure=True)) == (95, 2)

D1, D2, D3 = "2027-01-01", "2027-01-02", "2027-01-03"
temp = lambda t: 10 + t.astimezone(cwa.TST).hour // 3  # noqa: E731
EVENING = issue(T(D1 + "T17:00"), T(D1 + "T18:00"), ["多雲", "陰", "陰短暫雨", "短暫雨", "陰", "多雲時晴", "多雲局部短暫雨", "晴"] + ["晴"] * 16,
                [20, 20, 70, 60, 30, 20, 30, 10] + [0] * 16, temp, [(T(D1 + "T18:00"), "多雲", None), (T(D2 + "T06:00"), "陰短暫雨", 3), (T(D3 + "T06:00"), "晴", 6)])
TAIPEI, FAR = {"id": "taipei", "lat": 25.03, "lon": 121.57}, {"id": "islet", "lat": 20.7, "lon": 116.7}
asked = []


def server(blob, tag):
    def fetch(url, have=None):
        asked.append(have)
        return (None, have) if have == tag else (blob, tag)
    return fetch


with tempfile.TemporaryDirectory() as tmp:
    store, say = Path(tmp) / "x" / "cwa.json", []
    now = T(D1 + "T20:10")
    rows = cwa.update([TAIPEI, FAR], now, store, server(EVENING, "a"), say.append)
    assert set(rows) == {"taipei"} and rows["taipei"]["town"] == "信義區", rows  # the closest township; none within reach of the islet
    x = cwa.weather(rows["taipei"], now)
    assert (x["src"], x["at"], x["temp"], x["feels"], x["hum"], x["wmo"]) == ("CWA", "2027-01-01T12:00:00Z", 16.0, 14.0, 80.0, 2), x
    assert x["h3"] == {"t0": "2027-01-01T10:00:00Z", "w": "512215200", "t": [16, 17, 10, 11, 12, 13, 14, 15, 16]}, x["h3"]  # from the three we are in
    assert x["pop3"] == {"t0": "2027-01-01T10:00:00Z", "p": [20, 20, 70, 60, 30, 20, 30, 10, 0]}, x["pop3"]
    assert x["hours"] == {"t0": "2027-01-01T12:00:00Z", "p": "0000111111" + "0" * 14, "step": 3}, x["hours"]  # "局部" is no rain from 12 h
    assert (x["tmax"], x["tmin"], x["pop"], x["uvmax"]) == (17.0, 10.0, 70, None), x
    assert [(d["d"], d["tmax"], d["tmin"], d["pop"], d["wmo"]) for d in x["days"]] == [(D1, 17.0, 16.0, 20, 2), (D2, 17.0, 10.0, 70, 63), (D3, 17.0, 10.0, 0, 0)], x["days"]

    # the same issue an hour later: asked for with its tag, nothing is sent again
    assert cwa.update([TAIPEI], now + H, store, server(None, "a"), say.append) == rows and asked[-1] == "a", asked
    # the next issue: the hours of today before its first stay, for the highest of the day; its own hours are new
    later = T(D2 + "T05:20")
    NIGHT = issue(T(D2 + "T05:00"), T(D2 + "T06:00"), ["短暫雨"] * 2 + ["陰"] * 22, [80, 60] + [20] * 22, lambda t: 20, [(T(D2 + "T06:00"), "陰短暫雨", 2), (T(D3 + "T06:00"), "晴", 6)])
    rows = cwa.update([TAIPEI], later, store, server(NIGHT, "b"), say.append)
    x = cwa.weather(rows["taipei"], later)
    assert x["temp"] == 11.0 and x["h3"]["t"][:3] == [11, 20, 20] and x["h3"]["w"][:4] == "2221" and x["pop3"]["p"][:3] == [60, 80, 60], x
    assert (x["days"][0]["tmin"], x["days"][0]["tmax"], x["days"][0]["pop"], x["uvmax"]) == (10.0, 20.0, 80, 2.0), x  # the rain before 3 h is past
    assert cwa.weather(rows["taipei"], T(D2 + "T18:30"))["uvmax"] is None  # the sun is down
    # a place asked for the first time: the whole file again, and the other places keep theirs
    TWO = {"id": "xinyi", "lat": 25.04, "lon": 121.56}
    rows = cwa.update([TWO], later, store, server(NIGHT, "b"), say.append)
    assert asked[-1] is None and set(rows) == {"taipei", "xinyi"}, (asked, set(rows))

    def down(*a):
        raise OSError("no answer")
    assert set(cwa.update([TAIPEI], later + 2 * H, store, down, say.append)) == {"taipei", "xinyi"} and "no answer" in say[-1], say  # the last issue stands
    assert cwa.update([TAIPEI], T(D2 + "T23:30"), store, down, say.append) == {}  # for 18 hours
    assert cwa.weather(rows["taipei"], T("2027-01-09T12:00")) is None and cwa.weather(rows["taipei"], T("2026-12-30T12:00")) is None
    assert cwa.update([TAIPEI], now, Path(tmp) / "none.json", server(b"not a zip", "c"), say.append) == {} and say[-1].startswith("cwa failed"), say

# held back until the store description names the CWA: the old versions see a country without weather
TW = {"cc": "TW", "wx": x, "limits": ["forecast"]}
held = build.hold([TW, {"cc": "FR", "wx": {"src": "MET Norway"}}])
if build.POLICY["TW"].get("wx_hold"):
    assert held[0]["wx"] is None and held[0]["wx_next"] == x and held[0]["limits"] == ["forecast", "weather"] and "wx_next" not in held[1], held
    assert build.credits_next(held)["attr_next"][0].startswith("中央氣象署") and build.credits_next(held[1:]) == {}
    assert build.hold(held) == held
else:
    assert held[0] == TW
assert build.POLICY["TW"]["forecast"] is False and build.POLICY["TW"]["wx_only"] == "cwa"
print("cwa ok")
