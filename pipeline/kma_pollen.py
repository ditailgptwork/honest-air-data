"""Korea: the KMA's pollen risk index as issued (꽃가루농도위험지수 조회서비스 V3, data.go.kr 15085289, KOGL type 1).

Oak and pine in spring, weeds from August to October, four grades (0 low, 1 moderate, 2 high, 3 very high), issued at 06
and 18 h Korean time for the whole country at once. The app counts from 1 (1 low .. 4 very high; 0 = hardly any, which
the KMA does not issue), so a grade goes out one higher. Out of season nothing is asked for. A kind that stays low on
every day shown is left out, except in the weeks when it is usually high at that place.
"""
import datetime as dt
import json
from pathlib import Path

from . import kma_uv
from .common import clean, get_json, iso

BASE = "https://apis.data.go.kr/1360000/HealthWthrIdxServiceV3/"
OPS = {"oak": "getOakPollenRiskIdxV3", "pine": "getPinePollenRiskIdxV3", "weeds": "getWeedsPollenRiskndxV3"}  # as spelt there
MONTHS = {"oak": (3, 4, 5, 6), "pine": (3, 4, 5, 6), "weeds": (8, 9, 10)}
DAYS = ("today", "tomorrow", "dayaftertomorrow", "todaysaftertomorrow")  # as spelt there
STORE = Path("cache/kma_pollen.json")
YEAR = Path(__file__).with_name("pollen_kr.json")


def issues(now):
    """The last three issues, newest first: 06 and 18 h Korean time."""
    k = now + dt.timedelta(hours=9)
    top = k.replace(hour=18 if k.hour >= 18 else 6, minute=0, second=0, microsecond=0)
    if k.hour < 6:
        top = (k - dt.timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    return [(top - dt.timedelta(hours=12 * i)).strftime("%Y%m%d%H") for i in range(3)]


def grade(v):
    try:
        g = int(float(v))
    except (TypeError, ValueError):
        return None
    return g if 0 <= g <= 3 else None


def table(key, now, log=print, fetch=get_json, store=None):
    """{"base": issue, "kinds": {"oak": {area: {date: grade}}}}, kept between runs; None out of season."""
    month = (now + dt.timedelta(hours=9)).month
    kinds = [k for k in OPS if month in MONTHS[k]]
    if not kinds:
        return None
    store = store or STORE
    try:
        kept = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    want = issues(now)
    for when in want:
        if kept.get("base") == when:
            return kept
        got = {}
        try:
            for kind in kinds:
                day = dt.datetime.strptime(when, "%Y%m%d%H").date()
                for r in kma_uv.pages(BASE + OPS[kind], key, when, fetch) or []:
                    area = kma_uv.district(r)
                    days = {(day + dt.timedelta(days=i)).isoformat(): grade(r.get(f)) for i, f in enumerate(DAYS)}
                    days = {d: g for d, g in days.items() if g is not None}
                    if area and days:  # the 18 h issue leaves today empty: the 06 h value of the same day stays
                        old = ((kept.get("kinds") or {}).get(kind) or {}).get(area) or {}
                        got.setdefault(kind, {})[area] = {**{d: g for d, g in old.items() if d == day.isoformat()}, **days}
        except Exception as e:  # noqa: BLE001
            log(f"kma pollen {when}: {clean(e)[:140]}")
            break
        if got:
            kept = {"base": when, "read": iso(now), "kinds": got}
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_text(json.dumps(kept, separators=(",", ":")), encoding="utf-8")
            log(f"kma pollen {when}: " + ", ".join(f"{k} {len(v)}" for k, v in got.items()))
            return kept
    return kept if kept.get("base") in want else None


def usual(place, _all={}):
    """When each pollen is usually high at a Korean place, from ten years of this index (tools/make_pollen_kr.py):
    {"oak": [17, 34, "0146510000"]} = the usual first and last high day from April 1 (weeds: August 1) and the high days
    in ten of each week. Never a forecast."""
    if not _all:
        _all.update(json.loads(YEAR.read_text(encoding="utf-8"))["p"])
    return _all.get(place)


def in_season(kind, place, here, lead=10, tail=7):
    """The time of year when that pollen is usually high at the place, with some days on either side."""
    u = (usual(place) or {}).get(kind)
    if not u or u[0] is None:
        return False
    d0 = dt.date(here.year, 8 if kind == "weeds" else 4, 1)
    return d0 + dt.timedelta(days=u[0] - lead) <= here <= d0 + dt.timedelta(days=u[1] + tail)


def sheet(tab, rows, now):
    """One small file for the web calendar: {"p": {id: {"oak": [2, 3, 1]}}} for today and the two days after. Here 1 is
    low; a place or a kind that is left out is low on all three days."""
    here = (now + dt.timedelta(hours=9)).date().isoformat()
    return {"v": 1, "generated": iso(now), "by": "KMA", "base": tab["base"], "d0": here, "kinds": sorted(tab["kinds"]), "p": rows}


def today(tab, rec, now, places=(), days=3):
    """What a Korean place shows: {"by": "KMA", "d0": today, "l": {"oak": [2, 3, 1]}}, or None."""
    if not tab:
        return None
    here = (now + dt.timedelta(hours=9)).date()
    dates = [(here + dt.timedelta(days=i)).isoformat() for i in range(days)]
    codes, out = kma_uv.codes_of(rec, places), {}
    for kind, areas in tab["kinds"].items():
        vals = next((v for v in (kma_uv.values_of({"areas": areas}, c) for c in codes) if v), None) or {}
        row = [vals.get(d) for d in dates]
        # low on every day is worth a line only while people look for it: in the weeks when it is usually high
        if any((g or 0) >= 1 for g in row) or (row[0] is not None and in_season(kind, rec.get("id"), here)):
            out[kind] = [None if g is None else g + 1 for g in row]
    return {"by": "KMA", "d0": dates[0], "l": dict(sorted(out.items(), key=lambda kv: (-max(x or 0 for x in kv[1]), kv[0])))} if out else None
