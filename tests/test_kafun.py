"""Japan's pollen year: the block a place carries, Osaka's daily table, the link on the ministry's page, freshness."""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import kafun as K  # noqa: E402

U = dt.timezone.utc
D = K.data()
assert len(D["st"]) >= 30 and len(D["bud"]["p"]) == 47
for n, s in D["st"].items():
    assert 24 < s["lat"] < 46 and 123 < s["lon"] < 146 and len(s["wk"]) == 22 and len(s["st"]) == len(s["y"]), n
    assert all(dt.date(2027, *map(int, x.split("-"))) for x in s["st"]) and s["hi"] >= max(s["wk"]), n

points = [["130000", "130010", "44132", 35.69, 139.75], ["270000", "270000", "62078", 34.68, 135.52], ["016000", "016010", "14163", 43.06, 141.33],
          ["471000", "471010", "91197", 26.21, 127.69]]
now = dt.datetime(2027, 1, 5, 3, tzinfo=U)
tokyo = K.block({"lat": 35.68, "lon": 139.69}, now, points)
assert tokyo["at"] == "千代田区" and tokyo["km"] <= 8 and tokyo["st"] == ["02-13", "02-15", "02-14"] and "now" not in tokyo
assert tokyo["en"] == "Chiyoda, Tokyo" and tokyo["bud"] == {"a": "東京都", "en": "Tokyo", "ko": "도쿄", "p": 38, "yr": 10, "d": "2026-12-25"} and len(json.dumps(tokyo)) < 800
assert K.block({"lat": 26.21, "lon": 127.68}, now, points) is None  # Naha: no counting point within 100 km
assert "bud" not in K.block({"lat": 35.68, "lon": 139.69}, now)     # no JMA points: the calendar still stands

csv = "測定対象日（日付）,測定対象日（曜日）,スギ,ヒノキ科,その他\r\n2027/2/18,木,12.3,0,0\r\n2027/2/19,金,30,5.5,1\r\n2027/2/20,土,,,\r\n,,,,\r\n"
assert K.osaka_last(csv) == (dt.date(2027, 2, 19), 35.5) and K.osaka_last("a,b\r\n") is None
pack = {"result": {"resources": [{"name": "花粉捕集数一覧（2027年・茨木保健所）", "url": "https://data.bodik.jp/x/ib.csv"},
                                 {"name": "花粉捕集数一覧（2027年・泉佐野保健所）", "url": "http://elsewhere.example/iz.csv"}]}}
html = ('<a href="/content/1.pdf">スギ花粉</a> <a class="x" href="/content/2.pdf"><span>スギ・ヒノキ花粉合計</span></a>')
assert K.ministry_link(html) == "https://www.env.go.jp/content/2.pdf" and K.ministry_link("<p>none</p>") is None

K.ministry_table = lambda pdf, year: {"千代田区": ["2027-02-18", 12.0], "泉佐野市": ["2027-02-10", 1.0]}
feb = dt.datetime(2027, 2, 21, 3, tzinfo=U)
with tempfile.TemporaryDirectory() as t:
    st = Path(t) / "k.json"
    asked = []

    def raw(u):
        asked.append(u)
        return csv.encode("cp932")
    last = K.counts(feb, log=lambda s: None, fetch=lambda u: pack, raw=raw, page=lambda u: html, store=st)
    assert last == {"千代田区": ["2027-02-18", 12.0], "泉佐野市": ["2027-02-10", 1.0], "茨木市": ["2027-02-19", 35.5]}, last
    n = len(asked)
    assert K.counts(feb + dt.timedelta(hours=1), log=lambda s: None, fetch=lambda u: pack, raw=raw, page=lambda u: html, store=st) == last and len(asked) == n
assert K.counts(dt.datetime(2027, 9, 1, tzinfo=U)) == {}
b = K.block({"lat": 34.69, "lon": 135.5}, feb, points, last)
assert b["now"]["at"] == "茨木市" and b["now"]["n"] == 35.5 and b["now"]["d"] == "2027-02-19"  # Izumisano's is too old
assert "now" not in K.block({"lat": 34.69, "lon": 135.5}, feb + dt.timedelta(days=9), points, last)
print("test_kafun ok")
