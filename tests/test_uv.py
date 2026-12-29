"""Offline checks of kma_uv.py: paging, issue times, which area a place takes, slots kept as issued, the record."""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from pipeline import kma_uv as uv  # noqa: E402
from pipeline.common import iso  # noqa: E402

U = dt.timezone.utc
now = dt.datetime(2026, 12, 29, 11, 20, tzinfo=U)  # 20:20 in Korea
assert uv.issues(now) == ["2026122918", "2026122915", "2026122912", "2026122909"]
assert uv.issues(dt.datetime(2026, 12, 29, 15, 0, tzinfo=U))[0] == "2026123000"


def row(area, first=0):  # 18 h: 0, tomorrow 09 h: 1, 12 h: 3, 15 h: 2
    v = [first, 0, 0, 0, 0, 1, 3, 2] + [0] * 18
    return {"code": "A07_2", "areaNo": area, "date": "2026122918", **{f"h{3 * i}": str(x) for i, x in enumerate(v)}}


rows = [row("1100000000"), row("1111000000", 1), row("1111051500"), row("4111100000"), row("4111300000", 2), row("4211000000"), row("3611000000"), row("2671000000")]
asked = []


def fetch(url, q, timeout=None, tries=None):
    asked.append((q["time"], q["pageNo"]))
    if q["time"] == "2026122918":
        return {"response": {"header": {"resultCode": "03", "resultMsg": "NO_DATA"}}}
    part = rows[(q["pageNo"] - 1) * 5:q["pageNo"] * 5]
    return {"response": {"header": {"resultCode": "00"}, "body": {"totalCount": len(rows), "items": {"item": part}}}}


store = Path(tempfile.mkdtemp()) / "uv.json"
log = []
t = uv.table("k", now, log.append, fetch, store)
assert asked == [("2026122918", 1), ("2026122915", 1), ("2026122915", 2)] and t["base"] == "2026122915", asked
assert set(t["areas"]) == {"11000", "11110", "41111", "41113", "42110", "36110", "26710"}, t["areas"].keys()
asked.clear()
uv.table("k", now, log.append, fetch, store)  # kept: only the issue not out yet is asked for again
assert asked == [("2026122918", 1)], asked


def down(*a, **k):
    raise RuntimeError("timeout serviceKey=abc&x")


assert uv.table("k", now, log.append, down, store)["base"] == "2026122915" and "abc" not in log[-1], log
assert uv.table("k", now + dt.timedelta(hours=13), log.append, down, store) is None
assert uv.table("k", now, log.append, down, store.with_name("none.json")) is None

val = lambda c: (uv.values_of(t, c) or [None])[0]  # noqa: E731
assert val("11") == 0 and val("11110") == 1 and val("4111") == 0 and val("5111") == 0 and val("36") == 0 and val("99999") is None
seoul = {"id": "seoul", "cc": "KR", "lat": 37.57, "lon": 126.98}
gijang = {"id": "kr-26710", "cc": "KR", "lat": 35.24, "lon": 129.22}
town = {"id": "kr-x99", "cc": "KR", "lat": 35.30, "lon": 129.20}
assert uv.codes_of(town, [seoul, gijang, town]) == ["26710"] and uv.codes_of({**town, "lat": 33.0}, [seoul, gijang]) == []
assert uv.codes_of(gijang, [seoul, gijang, town]) == ["26710"]
merged = {"base": "2026122918", "areas": {"12240": [7], "12110": [8], "12870": [9], "12000": [1]}}
assert [uv.values_of(merged, c) for c in ("29", "4611", "46910", "29110", "46")] == [[7], [8], [9], None, None], "Gwangju and Jeonnam by their new codes"
t = {**t, "base": "2026122918"}
v = uv.values_of(t, "11")
assert uv.hourly(t, v, now.replace(minute=0), 24) == [0] * 13 + [1] * 3 + [3] * 3 + [2] * 3 + [0] * 2, uv.hourly(t, v, now.replace(minute=0), 24)
assert uv.hourly(t, v, now.replace(minute=0) - dt.timedelta(hours=6), 3) == [None] * 3

top = now.replace(minute=0)
m = {"t0": iso(top), "pm25": [9.0] * 30, "pm10": [20.0] * 30}
w = {"src": "KMA", "uvmax": None}
r = {**seoul, "model": m, "wx": w, "air": {}}
assert uv.put(r, t, now) and r["wx"]["uvmax"] == 3 and len(r["model"]["uv"]) == 30 and r["model"]["uv"][16] == 3 and r["uv_by"] == "KMA"
assert "uv" not in m and w["uvmax"] is None, "a district shares the weather of its city: the original stays as it was"
r2 = {**seoul, "model": None, "wx": None}
assert uv.put(r2, t, now) and r2["model"] is None and r2["wx"] is None
assert not uv.put({**seoul, "id": "kr-99999", "model": m, "wx": w}, t, now)
P = [p for p in json.loads(Path("places.json").read_text(encoding="utf-8")) if p["cc"] == "KR"]
none = [p["id"] for p in P if not uv.codes_of(p, P)]
assert not none, none
old = [c for p in P for c in uv.codes_of(p, P)[:1] if c[:2] in ("29", "46") and c not in uv.MOVED]
assert not old, old
print("uv ok", len(P), "places")
