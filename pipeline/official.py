"""Reference stations read at the agencies that run them, for v2.

On 2026-12-29 OpenAQ carried no reading of the European Environment Agency (the agency's own services were down),
so most of Europe had only low-cost sensors or the model. These countries publish the last hours of every station in
an open interface of their own. Each is read once a run and handed to stations.py as a reference monitor.

    de  Umweltbundesamt, Air Data API v4   Data licence Germany, attribution, 2.0
    pl  GIOS (EKOINFONET)                  CC BY 4.0          at most 1,500 calls a minute
    cz  CHMI open data                     CC BY 4.0
    be  IRCEL-CELINE, SOS API              CC BY 4.0
    nl  Luchtmeetnet                       reuse with the source named, at most 100 calls in 5 minutes
    fi  FMI open data                      CC BY 4.0          stations of the cities and of the FMI
    gb  Defra UK-AIR, SOS API              Open Government Licence v3.0

The terms were read at the source on 2026-12-29 (README, "Station networks"). The store description of every version
that reads v2 names these agencies with their official links; add a reader here only together with that line.
A reader that fails leaves the others alone, and what it said in the last hours stays usable while it is fresh."""
import datetime as dt
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

from . import sources
from .common import clean, get_json, get_text, haversine_km, iso, parse_iso

STORE = Path("cache/official.json")
META_DAYS = 7       # station lists are read again once a week
KEEP_H = sources.CALIB_H
TWIN_KM = 0.4       # the same station seen through OpenAQ's EEA feed
UTC = dt.timezone.utc
CET = dt.timezone(dt.timedelta(hours=1))
GAS = ("pm25", "pm10", "o3", "no2")


# ---------------------------------------------------------------- small helpers
def num(x):
    try:
        v = float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def when(text, tz):
    """'2026-12-28 24:00:00' in tz -> UTC. Midnight may be written as hour 24 of the day before."""
    t = dt.datetime.fromisoformat(text[:10]) + dt.timedelta(hours=int(text[11:13]), minutes=int(text[14:16]))
    return t.replace(tzinfo=tz).astimezone(UTC)


class Rows(dict):
    """station id -> {name, lat, lon, v: {pollutant: [value, end of the hour in UTC]}}; the newest usable value wins."""

    def put(self, sid, place, key, value, at):
        v = num(value)
        if place is None or v is None or v < 0 or (v == 0 and key in ("pm25", "pm10")) or v > sources.SANE_MAX[key]:
            return
        name, lat, lon = place
        r = self.setdefault(sid, {"name": name, "lat": lat, "lon": lon, "v": {}})
        old = r["v"].get(key)
        if old is None or parse_iso(old[1]) < at:
            r["v"][key] = [round(v, 1), iso(at)]


def text_of(url, params=None, timeout=60, tries=2):
    for attempt in range(tries):
        try:
            return get_text(url, params, timeout=timeout)
        except Exception:  # noqa: BLE001
            if attempt + 1 == tries:
                raise
            time.sleep(3)


# ---------------------------------------------------------------- Germany
UBA = "https://luftdaten.umweltbundesamt.de/api/air-data/v4"
UBA_COMPONENT = {"pm25": 9, "pm10": 1, "o3": 3, "no2": 5}


def uba_hour(t):
    """The API counts the hours of a day from 1 to 24, in CET all year."""
    t = t.astimezone(CET)
    return (str(t.date() - dt.timedelta(days=1)), 24) if t.hour == 0 else (str(t.date()), t.hour)


def uba(now, meta, near, get=get_json, text=text_of):
    if not meta:
        j = get(f"{UBA}/stations/json", {"lang": "en"}, timeout=60)
        meta = {}
        for sid, a in (j.get("data") or {}).items():
            lat, lon = num(a[8]), num(a[7])
            if not a[6] and lat and lon:
                meta[sid] = [str(a[2]).replace("_", " "), lat, lon]
    out = Rows()
    (d0, h0), (d1, h1) = uba_hour(now - dt.timedelta(hours=5)), uba_hour(now)
    for key, comp in UBA_COMPONENT.items():
        j = get(f"{UBA}/measures/json", {"date_from": d0, "time_from": h0, "date_to": d1, "time_to": h1, "component": comp,
                                         "scope": 2, "lang": "en"}, timeout=60)
        for sid, hours in (j.get("data") or {}).items() if isinstance(j.get("data"), dict) else ():
            for r in hours.values():
                out.put(sid, meta.get(sid), key, r[2], when(r[3], CET))
    return meta, out


# ---------------------------------------------------------------- Poland
GIOS = "https://api.gios.gov.pl/pjp-api/v1/rest"
WARSAW = ZoneInfo("Europe/Warsaw")


def _list(j):
    return next((v for v in (j or {}).values() if isinstance(v, list)), [])


def _field(row, *words):
    """Value of the first field whose name holds every word (the names are Polish sentences)."""
    return next((v for k, v in row.items() if all(w in k for w in words)), None)


def gios(now, meta, near, get=get_json, text=text_of, workers=5, pause=0.25):
    if not meta:
        meta = {"st": {}, "sens": {}}
        for a in _list(get(f"{GIOS}/station/findAll", {"page": 0, "size": 500}, timeout=60)):
            lat, lon = num(_field(a, "WGS84", "N")), num(_field(a, "WGS84", "E"))
            if lat and lon:
                meta["st"][str(_field(a, "Identyfikator stacji"))] = [_field(a, "Nazwa stacji"), lat, lon]

    def paced(items, one):
        def go(x):
            try:
                return x, one(x)
            except Exception:  # noqa: BLE001
                return x, None
            finally:
                time.sleep(pause)
        with ThreadPoolExecutor(workers) as ex:
            return list(ex.map(go, items))

    around = near(meta["st"], 6)
    ask = sorted({s for ids in around.values() for s in ids if s not in meta["sens"]})
    for sid, j in paced(ask, lambda s: get(f"{GIOS}/station/sensors/{s}", {"size": 100}, timeout=30, tries=2)):
        if j is None:
            continue
        codes = {str(_field(x, "Wskaźnik - kod")).replace(".", "").replace(",", "").lower(): _field(x, "Identyfikator stanowiska") for x in _list(j)}
        meta["sens"][sid] = {k: codes[k] for k in ("pm25", "pm10") if codes.get(k)}
    use = {s for ids in around.values() for s in [i for i in ids if meta["sens"].get(i, {}).get("pm25")][:3]}
    out = Rows()
    jobs = [(s, k, i) for s in sorted(use) for k, i in meta["sens"][s].items()]
    for (sid, key, _), j in paced(jobs, lambda t: get(f"{GIOS}/data/getData/{t[2]}", {"size": 5}, timeout=30, tries=2)):
        for r in _list(j):
            if r.get("Data") and _field(r, "Warto") is not None:
                out.put(sid, meta["st"].get(sid), key, _field(r, "Warto"), when(r["Data"], WARSAW))
    return meta, out


# ---------------------------------------------------------------- Czechia
CHMI = "https://opendata.chmi.cz/air_quality/now"
CHMI_COMPONENT = {"PM2_5": "pm25", "PM10": "pm10", "O3": "o3", "NO2": "no2"}
CHMI_OK = {"8", "10"}  # operative data, and operative data below the detection limit


def chmi(now, meta, near, get=get_json, text=text_of):
    if not meta:
        meta = {"st": {}, "reg": {}}
        for loc in get(f"{CHMI}/metadata/metadata.json", timeout=90)["data"]["Localities"]:
            at = loc.get("Localization") or {}
            lat, lon = num(at.get("LatAsNumber")), num(at.get("LonAsNumber"))
            regs = [(str(m["IdRegistration"]), CHMI_COMPONENT[m["ComponentCode"]]) for p in loc.get("MeasuringPrograms") or []
                    for m in p.get("Measurements") or [] if m.get("ComponentCode") in CHMI_COMPONENT]
            if lat and lon and regs:
                meta["st"][loc["LocalityCode"]] = [loc["Name"], lat, lon]
                meta["reg"].update({i: [loc["LocalityCode"], k] for i, k in regs})
    out = Rows()
    for line in text(f"{CHMI}/data/airquality_1h_avg_CZ.csv").splitlines()[1:]:
        c = [x.strip() for x in line.split(",")]
        if len(c) < 4 or c[2] not in CHMI_OK or c[0] not in meta["reg"]:
            continue
        code, key = meta["reg"][c[0]]
        out.put(code, meta["st"].get(code), key, c[3], parse_iso(c[1]) + dt.timedelta(hours=1))  # the file gives the start
    return meta, out


# ---------------------------------------------------------------- Belgium
IRCELINE = "https://geo.irceline.be/sos/api/v1/timeseries"
IRCELINE_PHENOMENON = {"pm25": 6001, "pm10": 5, "o3": 7, "no2": 8}


def irceline(now, meta, near, get=get_json, text=text_of):
    out = Rows()
    for key, ph in IRCELINE_PHENOMENON.items():
        for x in get(IRCELINE, {"expanded": "true", "phenomenon": ph}, timeout=60):
            last, st = x.get("lastValue") or {}, x.get("station") or {}
            c = (st.get("geometry") or {}).get("coordinates") or []
            label = (st.get("properties") or {}).get("label") or ""
            code, _, name = label.partition(" - ")
            if not last.get("timestamp") or len(c) < 2 or num(c[0]) is None or num(c[1]) is None:
                continue
            at = dt.datetime.fromtimestamp(last["timestamp"] / 1000, UTC)
            if now - at < dt.timedelta(hours=KEEP_H):
                out.put(code, [name.strip() or label, num(c[1]), num(c[0])], key, last.get("value"), at)
    return {}, out


# ---------------------------------------------------------------- United Kingdom
UKAIR = "https://uk-air.defra.gov.uk/sos-ukair/api/v1/timeseries"
UKAIR_WHAT = re.compile(r"-(?:Particulate|Ozone|Nitrogen|Sulphur|Carbon)\b.*$")  # "Reading New Town-Ozone (air)"


def ukair(now, meta, near, get=get_json, text=text_of):
    """The same kind of interface as IRCELINE, with the latitude first and -99 for a missing hour."""
    out = Rows()
    for key, ph in IRCELINE_PHENOMENON.items():
        for x in get(UKAIR, {"expanded": "true", "phenomenon": ph}, timeout=60):
            last, st = x.get("lastValue") or {}, x.get("station") or {}
            c = [num(v) for v in ((st.get("geometry") or {}).get("coordinates") or [])[:2]]
            name = UKAIR_WHAT.sub("", (st.get("properties") or {}).get("label") or "").strip()
            if not name or not last.get("timestamp") or len(c) < 2 or None in c:  # a few series have no station behind them
                continue
            at = dt.datetime.fromtimestamp(last["timestamp"] / 1000, UTC)
            if now - at < dt.timedelta(hours=KEEP_H):
                out.put(name, [name, max(c), min(c)], key, last.get("value"), at)
    return {}, out


# ---------------------------------------------------------------- Netherlands
NL = "https://api.luchtmeetnet.nl/open_api"
NL_DETAILS = 60  # station pages asked for in one run (100 calls in 5 minutes are allowed)


def luchtmeetnet(now, meta, near, get=get_json, text=text_of, pause=0.3):
    if not meta or len(meta.get("st", {})) < len(meta.get("all", ())):
        meta = meta or {"all": [], "st": {}}
        if not meta["all"]:
            page = last = 1
            while page <= min(last, 12):
                j = get(f"{NL}/stations", {"page": page, "order_by": "number"}, timeout=30)
                meta["all"] += [x["number"] for x in j.get("data") or []]
                last = int((j.get("pagination") or {}).get("last_page") or 1)
                page += 1
                time.sleep(pause)
        for n in [n for n in meta["all"] if n not in meta["st"]][:NL_DETAILS]:
            time.sleep(pause)
            try:
                d = get(f"{NL}/stations/{n}", timeout=30, tries=1)["data"]
            except Exception:  # noqa: BLE001
                continue
            c = [num(x) for x in (d.get("geometry") or {}).get("coordinates") or []]
            if len(c) >= 2 and None not in c[:2]:
                lon, lat = sorted(c[:2])  # in the Netherlands the longitude (3-7) is always the smaller of the two
                meta["st"][n] = [d.get("location") or n, lat, lon]
            else:
                meta["st"][n] = None
    out = Rows()
    span = {"start": iso(now - dt.timedelta(hours=4)), "end": iso(now + dt.timedelta(hours=1)), "order_by": "timestamp_measured",
            "order_direction": "desc"}
    for key in GAS:
        page = last = 1
        while page <= min(last, 4):
            j = get(f"{NL}/measurements", {**span, "formula": key.upper(), "page": page}, timeout=60)
            for r in j.get("data") or []:
                out.put(r["station_number"], meta["st"].get(r["station_number"]), key, r.get("value"), parse_iso(r["timestamp_measured"]))
            last = int((j.get("pagination") or {}).get("last_page") or 1)
            page += 1
            time.sleep(pause)
    return meta, out


# ---------------------------------------------------------------- Finland
FMI = "https://opendata.fmi.fi/wfs"
FMI_PARAM = {"PM25_PT1H_avg": "pm25", "PM10_PT1H_avg": "pm10", "O3_PT1H_avg": "o3", "NO2_PT1H_avg": "no2"}


def fmi(now, meta, near, get=get_json, text=text_of):
    x = text(FMI, {"service": "WFS", "version": "2.0.0", "request": "getFeature", "bbox": "19,59,32,71",
                   "storedquery_id": "urban::observations::airquality::hourly::multipointcoverage",
                   "parameters": ",".join(FMI_PARAM), "starttime": iso(now - dt.timedelta(hours=5))})
    names = {}
    for m in re.finditer(r"<gml:Point\b[^>]*>\s*<gml:name>([^<]*)</gml:name>\s*<gml:pos>\s*(\S+)\s+(\S+)\s*</gml:pos>", x):
        names[(m[2], m[3])] = m[1].strip()
    fields = re.findall(r'<swe:field\s+name="([^"]+)"', x)
    pos = re.search(r"<gmlcov:positions>(.*?)</gmlcov:positions>", x, re.S)
    val = re.search(r"<gml:doubleOrNilReasonTupleList>(.*?)</gml:doubleOrNilReasonTupleList>", x, re.S)
    out = Rows()
    if not pos or not val or not fields:
        raise ValueError("FMI: no observations in the answer")
    p, v, n = pos[1].split(), val[1].split(), len(fields)
    if len(p) // 3 != len(v) // n:
        raise ValueError("FMI: positions and values do not match")
    for i in range(len(p) // 3):
        lat, lon, t = p[3 * i:3 * i + 3]
        for k, f in enumerate(fields):
            if f in FMI_PARAM:
                out.put(f"{lat},{lon}", [names.get((lat, lon), "Suomi"), float(lat), float(lon)], FMI_PARAM[f], v[n * i + k],
                        dt.datetime.fromtimestamp(int(float(t)), UTC))
    return {}, out


# ---------------------------------------------------------------- all of them
# key: country, name shown, licence, reader, attribution (the app's share card takes the name before the bracket)
AGENCIES = {
    "uba": ("DE", "UBA", "Data licence Germany - attribution 2.0", uba,
            "Official stations: UBA (Umweltbundesamt, Germany): Umweltbundesamt mit Daten der Messnetze der Länder und des Bundes, "
            "Datenlizenz Deutschland - Namensnennung - Version 2.0 (https://www.govdata.de/dl-de/by-2-0). Not yet validated."),
    "gios": ("PL", "GIOŚ", "CC BY 4.0", gios,
             "Official stations: GIOŚ (Główny Inspektorat Ochrony Środowiska, Poland): Źródło danych: GIOŚ - EKOINFONET, CC BY 4.0. "
             "Not yet validated."),
    "chmi": ("CZ", "ČHMÚ", "CC BY 4.0", chmi,
             "Official stations: ČHMÚ (Český hydrometeorologický ústav, Czechia): opendata.chmi.cz, CC BY 4.0. Not yet validated."),
    "irceline": ("BE", "IRCELINE", "CC BY 4.0", irceline,
                 "Official stations: IRCELINE (Belgian Interregional Environment Agency): www.irceline.be, CC BY 4.0. Not yet validated."),
    "luchtmeetnet": ("NL", "Luchtmeetnet", "reuse with source", luchtmeetnet,
                     "Official stations: Luchtmeetnet (RIVM and partner networks, Netherlands): bron www.luchtmeetnet.nl. Not yet validated."),
    "fmi": ("FI", "FMI", "CC BY 4.0", fmi,
            "Official stations: FMI (Ilmatieteen laitos, Finland): Finnish Meteorological Institute open data, air quality observations of the "
            "cities and networks listed at https://www.ilmatieteenlaitos.fi/liite-2, CC BY 4.0. Not yet validated."),
    "ukair": ("GB", "Defra UK-AIR", "Open Government Licence v3.0", ukair,
              f"Official stations: Defra UK-AIR (United Kingdom): © Crown {dt.date.today().year} copyright Defra via uk-air.defra.gov.uk, licenced under the "
              "Open Government Licence (OGL, https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Not yet validated."),
}
COUNTRIES = {a[0] for a in AGENCIES.values()}
BY_NAME = {a[1].lower(): k for k, a in AGENCIES.items()}
ATTR = {k: a[4] for k, a in AGENCIES.items()}


def key_of(provider):
    """The agency a provider name belongs to, or None (then the station came through OpenAQ)."""
    return BY_NAME.get((provider or "").strip().lower())


def near_places(places, radius_km=25.0):
    """(stations, n) -> {place: its n nearest station ids within reach}, for the readers that ask station by station."""
    def near(stations, n):
        out = {}
        for p in places:
            box = [(haversine_km(p["lat"], p["lon"], s[1], s[2]), i) for i, s in stations.items()
                   if s and abs(s[1] - p["lat"]) < 0.3 and abs(s[2] - p["lon"]) < 0.8]
            out[p["id"]] = [i for d, i in sorted(box) if d <= radius_km][:n]
        return out
    return near


def refresh(places, now, store, log=print, agencies=None, workers=6):
    """Ask every agency that has places of ours. store: key -> {t, meta, rows}, kept between runs."""
    agencies = agencies or AGENCIES
    todo = [k for k, a in agencies.items() if any(p["cc"] == a[0] for p in places)]

    def one(key):
        cc, _, _, read, _ = agencies[key]
        kept = store.get(key) or {}
        meta = kept.get("meta") if kept.get("mt") and (now - parse_iso(kept["mt"])).days < META_DAYS else None
        t0 = time.time()
        try:
            new_meta, rows = read(now, meta, near_places([p for p in places if p["cc"] == cc]))
            err = ""
        except Exception as e:  # noqa: BLE001
            new_meta, rows, err = kept.get("meta"), {}, clean(e)[:90]
        merged = Rows(rows)
        for sid, r in (kept.get("rows") or {}).items():  # an hour that is missing now: what the station said before
            for k, (v, at) in r["v"].items():
                if (now - parse_iso(at)).total_seconds() <= KEEP_H * 3600:
                    merged.put(sid, [r["name"], r["lat"], r["lon"]], k, v, parse_iso(at))
        fresh = [r["v"]["pm25"] for r in rows.values() if "pm25" in r["v"]]
        age = sorted((now - parse_iso(t)).total_seconds() / 3600 for _, t in fresh)
        mt = kept.get("mt") if meta and new_meta is meta else iso(now)
        return key, {"t": iso(now), "mt": mt if new_meta else None, "meta": new_meta or None, "rows": merged}, (
            f"{key} {len(fresh)} PM2.5" + (f", {age[len(age) // 2]:.1f} h old" if age else "") + f", {time.time() - t0:.0f} s" + (f", FAILED {err}" if err else ""))

    lines = []
    if todo:
        with ThreadPoolExecutor(workers) as ex:
            for key, got, line in ex.map(one, todo):
                store[key] = got
                lines.append(line)
    log("official: " + "; ".join(lines))
    return store


def add_to(S, places, now, log=print, path=STORE):
    """Read the agencies and put their stations into S (stations.Stations)."""
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        store = {}
    refresh(places, now, store, log)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    twins = sum(S.add(key, store[key]["rows"], AGENCIES[key][1], AGENCIES[key][2], TWIN_KM) for key in AGENCIES if store.get(key))
    if twins:
        log(f"official: {twins} stations were in OpenAQ's EEA feed too, read at the agency only")
    return S
