"""Every open PM2.5 station at once, so that thousands of places can be served.

v1 asks OpenAQ once or more per city, which stops at about a hundred cities. Here the station list
(/v3/locations, once a day) and the latest readings (/v3/parameters/{id}/latest, every run) are read
in pages of 1000 and the nearest station of a place is looked up in memory. The choice itself is the
one of sources.openaq_nearest: the same licence gate, the same list of networks, monitors first, a
fresh reading before an older one, then distance."""
import datetime as dt
import json
import math
import time
from pathlib import Path

from . import sources
from .common import clean, get_json, haversine_km, iso, parse_iso, utcnow

META = Path("cache/stations.json")
META_KEEP_H = 20.0
PAGE = 1000
MAX_PAGES = 60
FLOOR = 1.0  # ug/m3: below this a low-cost sensor is at the end of its range
# Networks v2 may show on top of sources.LISTED. Their terms were read at the source on 2026-12-29, and the store
# description of the version that reads v2 (Not Fine 0.9.0) names them. v1 keeps its own list: the versions that
# read v1 do not name these. provider in OpenAQ -> (name shown, licence, 'fit' or 'show')
MORE = {"cpcb": ("CPCB", "GODL-India", "fit"),
        "taiwan": ("Taiwan MOENV", "Open Government Data License 1.0 (Taiwan)", "fit"),
        "hong kong": ("Hong Kong EPD", "DATA.GOV.HK Terms and Conditions 1.2", "show")}
# Listed for v1 but no longer named in the 0.9.0 description, so v2 leaves them out: one Palas station in the whole
# world, and the London network, which no place of ours was using (London is read at Defra now, official.py).
DROP = {"palas", "london air quality network"}


def _pages(url, params, headers, fetch, pause, stop=None):
    out = []
    for page in range(1, MAX_PAGES + 1):
        if page > 1:
            time.sleep(pause)
        rows = (fetch(url, {**params, "limit": PAGE, "page": page}, headers=headers, timeout=60) or {}).get("results") or []
        out += rows
        if len(rows) < PAGE or (stop and stop(rows)):
            break
    return out


def slim(loc):
    """What the choice needs from one /locations entry, in OpenAQ's own shape (sources._reading reads it)."""
    c = loc.get("coordinates") or {}
    return {"id": loc["id"], "name": loc.get("name"), "isMonitor": bool(loc.get("isMonitor")),
            "provider": {"name": sources._provider(loc)}, "coordinates": {"latitude": c.get("latitude"), "longitude": c.get("longitude")},
            "licenses": [{"id": x.get("id"), "name": x.get("name")} for x in loc.get("licenses") or []],
            "sensors": [{"id": s["id"], "parameter": {k: (s.get("parameter") or {}).get(k) for k in ("name", "units")}}
                        for s in loc.get("sensors") or [] if (s.get("parameter") or {}).get("name") in sources.WANT]}


class Stations:
    def __init__(self, key, now=None, fetch=get_json, pause=1.05, log=print):
        self.key, self.now, self.fetch, self.pause, self.log = key, now or utcnow(), fetch, pause, log
        self.locs, self.cells, self.vals, self.calls, self.census = {}, {}, {}, 0, {}

    # -- reading
    def _get(self, url, params=None, headers=None, timeout=30):
        self.calls += 1
        return self.fetch(url, params, headers=headers, timeout=timeout)

    def load(self):
        head = {"X-API-Key": self.key}
        sources.load_licences(self.key)
        meta = self._meta(head)
        self.locs = {}
        for loc in meta:
            name = sources._provider(loc) or "(none)"
            self.census[name] = self.census.get(name, 0) + 1
            more = MORE.get(name.strip().lower())
            if more:
                loc["provider"] = {"name": more[0]}
                loc["licenses"] = [{"name": more[1]}]
            use = more[2] if more else sources.licence_use(loc)
            c = loc["coordinates"]
            if name.strip().lower() in DROP or use is None or c.get("latitude") is None or c.get("longitude") is None or not (more or sources.listed(sources._provider(loc))):
                continue
            loc["_use"] = use
            self.locs[loc["id"]] = loc
            self.cells.setdefault((math.floor(c["latitude"]), math.floor(c["longitude"])), []).append(loc["id"])
        since = iso(self.now - dt.timedelta(hours=sources.CALIB_H))
        for pid in self._parameter_ids(head):
            time.sleep(self.pause)
            for r in _pages(f"{sources.OPENAQ}/parameters/{pid}/latest", {"datetime_min": since}, head, self._get, self.pause):
                lid = r.get("locationsId")
                if lid in self.locs:
                    self.vals.setdefault(lid, []).append({"sensorsId": r.get("sensorsId"), "value": r.get("value"),
                                                          "datetime": {"utc": (r.get("datetime") or {}).get("utc")}})
        self.log(f"stations: {len(self.locs)} usable, {len(self.vals)} with a reading in {sources.CALIB_H:.0f} h, {self.calls} calls")
        return self

    def add(self, key, rows, name, licence, twin_km=0.4):
        """Stations read at an agency itself (official.py), as reference monitors. The same station in OpenAQ's EEA
        feed is put aside, so that one instrument is never counted twice. Returns how many were."""
        gone = 0
        for sid, r in rows.items():
            if "pm25" not in r["v"]:
                continue
            for _, loc in list(self.near(r["lat"], r["lon"], twin_km)):
                who = (loc["provider"]["name"] or "").lower()
                if "eea" in who or "european environment" in who:
                    c = loc["coordinates"]
                    self.cells[(math.floor(c["latitude"]), math.floor(c["longitude"]))].remove(loc["id"])
                    del self.locs[loc["id"]]
                    gone += 1
            lid = f"{key}:{sid}"
            self.locs[lid] = {"id": lid, "name": r["name"], "isMonitor": True, "provider": {"name": name}, "licenses": [{"name": licence}],
                              "coordinates": {"latitude": r["lat"], "longitude": r["lon"]}, "_use": "fit",
                              "sensors": [{"id": f"{lid}:{k}", "parameter": {"name": k, "units": "µg/m³"}} for k in r["v"]]}
            self.cells.setdefault((math.floor(r["lat"]), math.floor(r["lon"])), []).append(lid)
            self.vals[lid] = [{"sensorsId": f"{lid}:{k}", "value": v, "datetime": {"utc": t}} for k, (v, t) in r["v"].items()]
        return gone

    def _meta(self, head):
        if META.exists():
            try:
                j = json.loads(META.read_text(encoding="utf-8"))
                if (self.now - parse_iso(j["at"])).total_seconds() < META_KEEP_H * 3600:
                    return j["locations"]
            except (ValueError, KeyError):
                pass
        rows = _pages(f"{sources.OPENAQ}/locations", {"parameters_id": 2, "order_by": "id", "sort_order": "asc"}, head, self._get, self.pause)
        old = iso(self.now - dt.timedelta(days=7))
        locs = [slim(x) for x in rows if ((x.get("datetimeLast") or {}).get("utc") or "") >= old]
        META.parent.mkdir(parents=True, exist_ok=True)
        META.write_text(json.dumps({"at": iso(self.now), "locations": locs}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        self.log(f"stations: list refreshed, {len(rows)} PM2.5 locations, {len(locs)} alive this week")
        return locs

    def _parameter_ids(self, head):
        """OpenAQ gives one id per pollutant and unit (o3 in ppm and in ug/m3 are two parameters)."""
        time.sleep(self.pause)
        rows = (self._get(f"{sources.OPENAQ}/parameters", {"limit": 1000}, headers=head) or {}).get("results") or []
        ids = [r["id"] for r in rows if r.get("name") in sources.WANT]
        return sorted(ids, key=lambda i: (i != 2, i)) or [2, 1]

    # -- choosing
    def near(self, lat, lon, radius_km=25.0):
        a, b = math.floor(lat), math.floor(lon)
        w = 1 + int(radius_km / max(20.0, 111.0 * math.cos(math.radians(min(abs(lat) + 1, 85)))))
        for i in range(a - 1, a + 2):
            for j in range(b - w, b + w + 1):
                for lid in self.cells.get((i, (j + 180) % 360 - 180), ()):
                    c = self.locs[lid]["coordinates"]
                    d = haversine_km(lat, lon, c["latitude"], c["longitude"])
                    if d <= radius_km:
                        yield d, self.locs[lid]

    @staticmethod
    def off_the_floor(cands):
        """A low-cost sensor that reads next to nothing goes behind the others when the next ones read clearly more
        (Tel Aviv, 2026-12-29: 0.2 at 8 km, 2.9 to 3.5 around it). Reference monitors stay where they are."""
        floor = [c for c in cands if not c[1].get("monitor") and c[1]["pm25"] < FLOOR]
        rest = [c for c in cands if c not in floor]
        near = sorted(r["pm25"] for _, r in rest[:5])
        return rest + floor if floor and len(near) >= 2 and near[len(near) // 2] >= 2 * FLOOR else cands

    def pick(self, lat, lon, monitors_only=False, max_age_h=sources.CALIB_H, fresh_h=sources.FRESH_H, radius_km=25.0):
        """The same answer as sources.openaq_nearest, from memory."""
        cands = []
        for d, loc in self.near(lat, lon, radius_km):
            rows = self.vals.get(loc["id"])
            if not rows or (monitors_only and not loc["isMonitor"]):
                continue
            sensors = {s["id"]: s["parameter"] for s in loc["sensors"]}
            r = sources._reading({"results": rows}, loc, sensors, d, self.now, max_age_h, fresh_h)
            if r:
                cands.append(((0 if loc["isMonitor"] else 1, 0 if r["age_h"] <= fresh_h else 1, d), r))
        if not cands:
            return None
        cands.sort(key=lambda x: x[0])
        cands = self.off_the_floor(cands)
        pick = dict(cands[0][1])
        pick["near"] = [r["pm25"] for _, r in cands[1:6]]
        if not pick.get("fit_ok"):
            cal = next((r for _, r in cands if r.get("fit_ok")), None)
            if cal:
                pick["calib"] = cal
        return pick
