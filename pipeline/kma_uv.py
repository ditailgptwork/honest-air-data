"""Korea: the UV index as the Korea Meteorological Administration issues it.

생활기상지수 조회서비스 V5, getUVIdxV5 (data.go.kr 15085288, KOGL type 1: source shown). One issue holds every area of the
country with a value for every third hour, three days on; a new one comes every three hours. Under 기상법 17조 it is passed
on as issued: an hour carries the value of the three-hour slot it falls in, and nothing is worked out in between. The CAMS
UV series stays off in Korea (policy.json, uv: false).
"""
import datetime as dt
import json
import re
from pathlib import Path

from .common import clean, get_json, haversine_km, iso

URL = "https://apis.data.go.kr/1360000/LivingWthrIdxServiceV5/getUVIdxV5"
STORE = Path("cache/kma_uv.json")
TIMEOUT = (6, 30)
ROWS = 1000
OLD_H = 12  # an issue older than this is not shown
# the cities of v1 by administrative code (the others carry theirs in the id: kr-11110)
CODE = {"seoul": "11", "busan": "26", "daegu": "27", "incheon": "28", "gwangju": "29", "daejeon": "30", "ulsan": "31",
        "sejong": "36", "suwon": "4111", "seongnam": "4113", "uijeongbu": "4115", "pyeongtaek": "4122", "goyang": "4128",
        "cheongju": "4311", "chungju": "4313", "cheonan": "4413", "mokpo": "4611", "yeosu": "4613", "pohang": "4711",
        "andong": "4717", "changwon": "4812", "jinju": "4817", "jeju": "5011", "chuncheon": "5111", "wonju": "5113",
        "gangneung": "5115", "jeonju": "5211", "gunsan": "5213",
        "kr-x29": "28720", "kr-x30": "28720", "kr-x31": "28720"}  # Baengnyeong, Yeonpyeong, Deokjeok: Ongjin county
RENAMED = {"51": "42", "52": "45"}  # 강원 and 전북 got new codes in 2023 and 2024; the table may still hold the old ones


def issues(now):
    """The last four issue times in Korean time, newest first."""
    k = (now + dt.timedelta(hours=9)).replace(minute=0, second=0, microsecond=0)
    k -= dt.timedelta(hours=k.hour % 3)
    return [(k - dt.timedelta(hours=3 * i)).strftime("%Y%m%d%H") for i in range(4)]


def read(key, when, fetch=get_json):
    """One issue: {area (5 digits): values}, city and district level only. None when it is not out yet."""
    out, page, seen = {}, 1, 0
    while True:
        j = fetch(URL, {"serviceKey": key, "pageNo": page, "numOfRows": ROWS, "dataType": "JSON", "areaNo": "", "time": when},
                  timeout=TIMEOUT, tries=2)
        head = j["response"]["header"]
        code = str(head.get("resultCode")).zfill(2)
        if code == "03":
            return None
        if code != "00":
            raise RuntimeError(f"KMA UV {code} {head.get('resultMsg')}")
        body = j["response"]["body"]
        rows = (body.get("items") or {}).get("item") or []
        for r in rows:
            area = str(r.get("areaNo") or "")
            if len(area) != 10 or not area.endswith("00000"):
                continue
            hs = sorted((int(m.group(1)), r[k]) for k in r for m in [re.fullmatch(r"h(\d+)", k)] if m)
            vals = [None if v in (None, "", "-") else int(float(v)) for _, v in hs]
            if [h for h, _ in hs] == list(range(0, 3 * len(hs), 3)) and any(v is not None for v in vals):
                out[area[:5]] = vals
        seen += len(rows)
        if not rows or seen >= int(body.get("totalCount") or 0) or page >= 9:
            return out or None
        page += 1


def table(key, now, log=print, fetch=get_json, store=None):
    """The newest issue: {"base": "2026122918" (Korean time), "areas": {...}}, kept between runs. None if none is recent."""
    store = store or STORE
    try:
        kept = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    want = issues(now)
    for when in want:
        if kept.get("base") == when:
            return kept
        try:
            areas = read(key, when, fetch)
        except Exception as e:  # noqa: BLE001
            log(f"kma uv {when}: {clean(e)[:140]}")
            break
        if areas:
            kept = {"base": when, "read": iso(now), "areas": areas}
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_text(json.dumps(kept, separators=(",", ":")), encoding="utf-8")
            log(f"kma uv {when}: {len(areas)} areas")
            return kept
    return kept if kept.get("base") in want else None


def code_of(place, places=()):
    """The administrative code of a place: its own, else that of the nearest place that has one."""
    own = lambda p: CODE.get(p["id"]) or (p["id"][3:] if re.fullmatch(r"kr-\d{5}", p["id"]) else None)  # noqa: E731
    c = own(place)
    if c:
        return c
    near = [(haversine_km(place["lat"], place["lon"], p["lat"], p["lon"]), own(p)) for p in places if p["cc"] == "KR" and own(p)]
    d, c = min(near, default=(999.0, None))
    return c if d <= 25 else None


def values_of(tab, code):
    """The issued values for an administrative code: the area itself, else its first district."""
    if not tab or not code:
        return None
    areas = tab["areas"]
    for c in (code, RENAMED.get(code[:2], "") + code[2:] if code[:2] in RENAMED else None):
        if not c:
            continue
        if c.ljust(5, "0") in areas:
            return areas[c.ljust(5, "0")]
        inside = sorted(a for a in areas if a.startswith(c.rstrip("0") if len(c) == 5 else c))
        if inside:
            return areas[inside[0]]
    return None


def hourly(tab, vals, t0, n):
    """n values from the hour t0 (UTC), each the value of its three-hour slot; None past the end or before the start."""
    base = dt.datetime.strptime(tab["base"], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc) - dt.timedelta(hours=9)
    out = []
    for i in range(n):
        k = int(((t0 + dt.timedelta(hours=i)) - base).total_seconds() // 10800)
        out.append(vals[k] if 0 <= k < len(vals) else None)
    return out


def put(rec, tab, now, places=()):
    """Sets the UV of a Korean record: the hourly line beside the outlook, and the day's highest beside the weather."""
    vals = values_of(tab, code_of(rec, places))
    if not vals:
        return False
    top = now.replace(minute=0, second=0, microsecond=0)
    day = hourly(tab, vals, top, 24)
    if all(v is None for v in day):
        return False
    m = rec.get("model")
    if m and m.get("t0") and m.get("pm25"):
        t0 = dt.datetime.fromisoformat(m["t0"].replace("Z", "+00:00"))
        rec["model"] = {**m, "uv": hourly(tab, vals, t0, len(m["pm25"]))}
    if rec.get("wx"):
        rec["wx"] = {**rec["wx"], "uvmax": max(v for v in day if v is not None)}
    rec["uv_by"] = "KMA"
    return True
