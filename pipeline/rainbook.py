"""Rain book: the KMA's call for tomorrow's daytime rain, set beside the KMA's own measurement (forecast scoring).

Design: hazard_app/_NotFine_예보채점_설계_2026-12-01.md. One question per city and day: does rain or snow fall between
06 and 21 h local time? The call is the village forecast as issued, written down once, from the first run at or after
18 h the day before (precipitation type above 0 in any of those 16 hours, sources.kma_call). The answer is the nearest
ASOS station's hourly precipitation over the same hours (0.1 mm or more in any hour). data.go.kr 15057210 serves data
up to the day before, so a day is judged from the next local day on. We issue no forecast of our own: the app sets the
KMA's call beside the KMA's measurement.

Like ledger.json the file is carried forward through the published site, with a copy in the Actions cache.
"""
import datetime as dt
import json
import os
from pathlib import Path

from .common import clean, get_json, iso, parse_iso

URL = os.environ.get("RAINBOOK_URL", "https://ditailgptwork.github.io/honest-air-data/v1/rainbook.json")
ASOS = "https://apis.data.go.kr/1360000/AsosHourlyInfoService/getWthrDataList"
VERSION = 1
KEEP_D = 45        # days kept in the book
WINDOW_D = 30      # days counted for the umbrella line
CALL_H = 18        # the call comes from the first run at or after this local hour, the day before
H0, H1 = 6, 21     # daytime hours judged, local, inclusive
MIN_MM = 0.1
MAX_TRIES = 8
RETRY_H = 3        # no data yet: ask again after this many hours
BUDGET = 40        # ASOS calls per run at most
KST = dt.timezone(dt.timedelta(hours=9))
# Nearest ASOS (synoptic) station for each Korean city. The station's own name comes back with every reading and is
# kept in the book, so a wrong number shows up in rainbook.json.
STN = {"seoul": 108, "busan": 159, "incheon": 112, "daegu": 143, "daejeon": 133, "gwangju": 156, "ulsan": 152,
       "sejong": 239, "suwon": 119, "seongnam": 108, "goyang": 108, "uijeongbu": 98, "pyeongtaek": 232,
       "cheongju": 131, "chungju": 127, "cheonan": 232, "jeonju": 146, "gunsan": 140, "changwon": 155, "jinju": 192,
       "pohang": 138, "andong": 136, "chuncheon": 101, "wonju": 114, "gangneung": 105, "mokpo": 165, "yeosu": 168,
       "jeju": 184}


class NoData(Exception):
    """The station has no (complete) hours for that day yet."""


def load(url=URL, fallback=Path("cache/rainbook.json")):
    """(cities, source) as in ledger.load: 'site', 'new' (first run), 'cache' (site unreadable) or 'lost'."""
    try:
        j = get_json(url, {"t": int(dt.datetime.now(dt.timezone.utc).timestamp())}, tries=3, pause=2.0)
        if isinstance(j, dict) and j.get("v") == VERSION:
            return j.get("cities", {}), "site"
        return {}, "new"
    except Exception as e:  # noqa: BLE001
        if "HTTP 404" in str(e):
            return {}, "new"
    try:
        j = json.loads(Path(fallback).read_text(encoding="utf-8"))
        if isinstance(j, dict) and j.get("v") == VERSION:
            return j.get("cities", {}), "cache"
    except Exception:  # noqa: BLE001
        pass
    return {}, "lost"


def _local(now):
    return now.astimezone(KST)


def snap(book, city_id, call, now):
    """Write down tomorrow's call once, from the first run at or after CALL_H local time. True if written."""
    if not call or call.get("fc") is None:
        return False
    local = _local(now)
    if local.hour < CALL_H or call.get("d") != (local.date() + dt.timedelta(days=1)).isoformat():
        return False
    days = book.setdefault(city_id, {}).setdefault("days", {})
    if (days.get(call["d"]) or {}).get("fc") is not None:
        return False
    days[call["d"]] = {"fc": int(call["fc"]), "pop": call.get("pop"), "at": iso(now)}
    return True


def _num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return 0.0  # the service leaves the field empty when nothing fell


def parse_asos(j):
    """{"ob", "mm", "stn", "n"} from a getWthrDataList answer; NoData when the day is not (fully) there yet."""
    head = j["response"]["header"]
    code = str(head.get("resultCode"))
    if code == "03":
        raise NoData()
    if code != "00":
        raise RuntimeError(f"ASOS {code} {head.get('resultMsg')}")
    items = ((j["response"].get("body") or {}).get("items") or {}).get("item") or []
    if isinstance(items, dict):
        items = [items]
    if len(items) < H1 - H0 + 1:
        raise NoData()
    mm = [_num(it.get("rn")) for it in items]
    return {"ob": 1 if any(v >= MIN_MM for v in mm) else 0, "mm": round(sum(mm), 1),
            "stn": str(items[0].get("stnNm") or ""), "n": len(items)}


def asos_day(key, stn, d):
    """The station's hours H0..H1 of local day d (YYYY-MM-DD)."""
    ymd = d.replace("-", "")
    return parse_asos(get_json(ASOS, {
        "serviceKey": key, "pageNo": 1, "numOfRows": 30, "dataType": "JSON", "dataCd": "ASOS", "dateCd": "HR",
        "startDt": ymd, "startHh": f"{H0:02d}", "endDt": ymd, "endHh": f"{H1:02d}", "stnIds": stn},
        timeout=(6, 20), tries=2))


def observe(book, key, now, fetch=None, budget=BUDGET):
    """Fill in the measurement of every past day still open (one call per station and day). Returns a status note."""
    fetch = fetch or asos_day
    today = _local(now).date()
    done, wait, fail, seen = 0, 0, [], {}
    for city_id in sorted(book):
        stn = STN.get(city_id)
        for d, e in sorted((book[city_id].get("days") or {}).items()):
            if stn is None or e.get("ob") is not None or e.get("fc") is None:
                continue
            if dt.date.fromisoformat(d) >= today or e.get("tries", 0) >= MAX_TRIES:
                continue
            if e.get("next") and parse_iso(e["next"]) > now:
                continue
            k = (stn, d)
            if k not in seen:
                if budget <= 0:
                    break
                budget -= 1
                try:
                    seen[k] = fetch(key, stn, d)
                except NoData:
                    seen[k] = None
                except Exception as ex:  # noqa: BLE001
                    seen[k] = ex
            r = seen[k]
            if isinstance(r, dict):
                e.update(ob=r["ob"], mm=r["mm"], stn=r.get("stn"))
                e.pop("next", None)
                done += 1
            else:
                e["tries"] = e.get("tries", 0) + 1
                e["next"] = iso(now + dt.timedelta(hours=RETRY_H if r is None else 1))
                if r is None:
                    wait += 1
                else:
                    fail.append(f"{city_id} {d}: {clean(r)[:80]}")
    note = f"rainbook: {done} days judged, {wait} waiting for ASOS, {len(seen)} calls"
    return note + (" | " + "; ".join(fail[:4]) if fail else "")


def verify(book, city_id, now):
    """What the app shows for a city: the last WINDOW_D days judged, the latest one, and today's and tomorrow's calls."""
    days = (book.get(city_id) or {}).get("days") or {}
    if not days:
        return None
    today = _local(now).date()
    judged = [(d, e) for d, e in sorted(days.items())
              if e.get("ob") is not None and e.get("fc") is not None
              and 0 < (today - dt.date.fromisoformat(d)).days <= WINDOW_D]
    said = [e for _, e in judged if e["fc"] == 1]
    out = {"n": len(judged), "said": len(said), "came": sum(1 for e in said if e["ob"] == 1),
           "quiet": len(judged) - len(said), "dry": sum(1 for _, e in judged if e["fc"] == 0 and e["ob"] == 0)}
    if judged:
        d, e = judged[-1]
        out["last"] = {"d": d, "fc": e["fc"], "ob": e["ob"], "mm": e.get("mm")}
    for name, day in (("today", today), ("next", today + dt.timedelta(days=1))):
        e = days.get(day.isoformat())
        if e and e.get("fc") is not None:
            out[name] = {"d": day.isoformat(), "fc": e["fc"], "pop": e.get("pop")}
    return out


def prune(book, now):
    cut = _local(now).date() - dt.timedelta(days=KEEP_D)
    for city_id in list(book):
        days = book[city_id].get("days") or {}
        for d in [d for d in days if dt.date.fromisoformat(d) < cut]:
            del days[d]
        if not days:
            del book[city_id]
    return book


def stats(book, source):
    es = [e for c in book.values() for e in (c.get("days") or {}).values()]
    return {"from": source, "cities": len(book), "calls": len(es), "judged": sum(1 for e in es if e.get("ob") is not None)}


def payload(book, now):
    return {"v": VERSION, "generated": iso(now), "keep_d": KEEP_D, "hours": [H0, H1], "min_mm": MIN_MM,
            "call_h": CALL_H, "stations": STN, "cities": book}
