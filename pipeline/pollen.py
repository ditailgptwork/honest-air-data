"""Pollen in Europe: levels for today and the next days from the CAMS regional forecast.

One request a day (the 00 UTC run, whole domain, 0.1 degree, surface, every 3 h, zipped NetCDF). For each place the
daily mean of its own local day is turned into a level with published station scales:

- alder, hazel, birch, grass, mugwort, ragweed: MeteoSwiss, load classes of allergenic pollen (daily mean, grains/m3)
- olive: Spanish Aerobiology Network (Galan et al. 2007), which has three classes

CAMS states that its pollen fields are not validated and experimental, so only levels go out, never grain counts, and
the app calls them a forecast. Nothing is published for a pollen that stays below the first class, nor where
policy.json turns forecasts off."""
import datetime as dt
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from .common import clean, iso, parse_iso

CACHE = Path("cache/pollen.json")
DATASET = "cams-europe-air-quality-forecasts"
BOX = (30.0, 72.0, -25.0, 45.0)  # south, north, west, east
STEP_H, LAST_H = 3, 93
KEEP_H = 54.0
# lower limits of low, moderate, high, very high
SCALE = {"alder": (1, 11, 70, 250), "hazel": (1, 11, 70, 250), "birch": (1, 11, 70, 300), "grass": (1, 20, 50, 150),
         "mugwort": (1, 6, 15, 50), "ragweed": (1, 6, 11, 40), "olive": (1, 51, 201)}
# months in which a pollen is asked for, a month wider than its usual season in Europe
MONTHS = {"alder": (12, 1, 2, 3, 4), "hazel": (12, 1, 2, 3, 4), "birch": (3, 4, 5, 6), "olive": (4, 5, 6, 7),
          "grass": (3, 4, 5, 6, 7, 8, 9), "mugwort": (6, 7, 8, 9), "ragweed": (7, 8, 9, 10)}

_FETCH = r'''
import cdsapi, json, sys
cdsapi.Client(quiet=True, progress=False).retrieve("%s", json.loads(sys.argv[1]), sys.argv[2])
''' % DATASET


def level(kind, mean):
    """0 = below the first class."""
    return sum(1 for lim in SCALE[kind] if mean is not None and round(mean) >= lim)


def expected_base(now):
    """The run of the day: hours 0-48 are out by 08 UTC, the rest by 10 UTC."""
    d0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return d0 if now >= d0 + dt.timedelta(hours=10, minutes=15) else d0 - dt.timedelta(days=1)


def inside(p):
    s, n, w, e = BOX
    return s <= p["lat"] <= n and w <= p["lon"] <= e


def load_cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def request(base):
    kinds = [k for k in SCALE if base.month in MONTHS[k]]
    return {"variable": [f"{k}_pollen" for k in kinds], "model": ["ensemble"], "level": ["0"], "type": ["forecast"],
            "date": [f"{base:%Y-%m-%d}/{base:%Y-%m-%d}"], "time": ["00:00"],
            "leadtime_hour": [str(h) for h in range(0, LAST_H + 1, STEP_H)], "data_format": "netcdf_zip"}


def start(now, places, workdir=Path("cache"), log=print):
    """Begins the download beside the rest of the run when a newer forecast should exist, or new places came in."""
    if not os.environ.get("ADS_API_KEY"):
        return None
    cache, base = load_cache(), expected_base(now)
    want = {p["id"] for p in places if inside(p)}
    if not want or (cache and parse_iso(cache["base"]) >= base and want <= set(cache["asked"])):
        return None
    if not request(base)["variable"]:
        return None
    workdir.mkdir(parents=True, exist_ok=True)
    out = workdir / "pollen.zip"
    out.unlink(missing_ok=True)
    env = dict(os.environ, CDSAPI_URL="https://ads.atmosphere.copernicus.eu/api", CDSAPI_KEY=os.environ["ADS_API_KEY"])
    try:
        p = subprocess.Popen([sys.executable, "-c", _FETCH, json.dumps(request(base)), str(out)], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except OSError as e:
        log(f"pollen: {clean(e)}")
        return None
    return {"proc": p, "base": base, "out": out}


def read(path, base):
    """kind -> (hours after base, lats, lons, values[time, lat, lon]) from the zipped NetCDF, told apart by its labels."""
    import xarray as xr
    folder = Path(path).with_suffix("")
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith(".nc")]
        z.extractall(folder, names)
    out = {}
    for n in names:
        with xr.open_dataset(folder / n, decode_times=False) as ds:
            lat = next(k for k in ds.coords if k.lower().startswith("lat"))
            lon = next(k for k in ds.coords if k.lower().startswith("lon"))
            lats, lons = np.asarray(ds[lat].values, float), np.asarray(ds[lon].values, float)
            for v in ds.data_vars:
                label = " ".join(str(x) for x in (v, ds[v].attrs.get("species", ""), ds[v].attrs.get("long_name", ""),
                                                  ds[v].attrs.get("standard_name", ""))).lower()
                kind = next((k for k in SCALE if k in label), None) or \
                    {"apg_conc": "alder", "bpg_conc": "birch", "gpg_conc": "grass", "opg_conc": "olive",
                     "mpg_conc": "mugwort", "rwpg_conc": "ragweed", "hpg_conc": "hazel"}.get(str(v).lower())
                if not kind:
                    continue
                a = np.asarray(ds[v].values, float).squeeze()
                if a.ndim != 3:
                    continue
                hours = np.asarray(ds["time"].values, float) if "time" in ds.variables else np.arange(a.shape[0]) * STEP_H
                if hours.max() > 24 * 30:  # some files count minutes or seconds
                    hours = hours / (60 if hours.max() <= 60 * 24 * 30 else 3600)
                if len(hours) != a.shape[0] or hours.max() < 1:
                    hours = np.arange(a.shape[0]) * STEP_H
                out[kind] = (hours, lats, lons, a)
        (folder / n).unlink(missing_ok=True)
    return out


def daily(fields, places, base):
    """id -> {"d0": first local date, "v": {kind: [daily mean, ...]}}, for the kinds that reach the first class."""
    out = {}
    for p in places:
        if not inside(p):
            continue
        tz = ZoneInfo(p["tz"]) if p.get("tz") else dt.timezone.utc
        first, vals = base.astimezone(tz).date(), {}
        for kind, (hours, lats, lons, a) in fields.items():
            x = p["lon"] % 360 if lons.max() > 180 else p["lon"]
            i, j = int(np.abs(lats - p["lat"]).argmin()), int(np.abs(lons - x).argmin())
            by = {}
            for h, v in zip(hours, a[:, i, j]):
                if np.isfinite(v):
                    n = ((base + dt.timedelta(hours=float(h))).astimezone(tz).date() - first).days
                    by.setdefault(n, []).append(max(float(v), 0.0))
            row = [round(float(np.mean(by[n])), 1) if len(by.get(n, ())) >= 5 else None for n in range(0, 5)]
            while row and row[-1] is None:
                row.pop()
            if any(v is not None and level(kind, v) for v in row):
                vals[kind] = row
        out[p["id"]] = {"d0": first.isoformat(), "v": vals}
    return out


def finish(job, places, wait_s=420, log=print):
    """The new day when the download made it, else the last one."""
    cache = load_cache()
    if not job:
        return cache
    p, base, path = job["proc"], job["base"], job["out"]
    try:
        text, _ = p.communicate(timeout=wait_s)
        if p.returncode != 0 or not path.exists():
            raise RuntimeError(" | ".join((text or "").strip().splitlines()[-2:]) or "no file")
        fields = read(path, base)
        if not fields:
            raise RuntimeError("no pollen field in the file")
        cache = {"base": iso(base), "kinds": sorted(fields), "asked": sorted(q["id"] for q in places if inside(q)),
                 "places": daily(fields, places, base)}
        CACHE.write_text(json.dumps(cache, separators=(",", ":")), encoding="utf-8")
        top = {k: round(float(np.nanmax(f[3])), 1) for k, f in fields.items()}
        log(f"pollen: run {iso(base)}, {len(cache['places'])} places, "
            f"{sum(1 for v in cache['places'].values() if v['v'])} with pollen, highest {top}")
    except subprocess.TimeoutExpired:
        p.kill()
        log(f"pollen: run {iso(base)} still queued, the last one stays")
    except Exception as e:  # noqa: BLE001
        log(f"pollen: {clean(e)[:200]}")
    finally:
        path.unlink(missing_ok=True)
    return cache


def today(cache, p, now, limits=(), days=3):
    """What a place shows: {"d0": today there, "l": {kind: [level today, tomorrow, the day after]}}, or None."""
    if not cache or "forecast" in limits or (now - parse_iso(cache["base"])).total_seconds() > KEEP_H * 3600:
        return None
    rec = cache["places"].get(p["id"])
    if not rec or not rec["v"]:
        return None
    here = now.astimezone(ZoneInfo(p["tz"]) if p.get("tz") else dt.timezone.utc).date()
    skip = (here - dt.date.fromisoformat(rec["d0"])).days
    out = {}
    for kind, row in rec["v"].items():
        cut = row[skip:skip + days] if skip >= 0 else []
        if cut and cut[0] is not None and any(v is not None and level(kind, v) for v in cut):
            out[kind] = [None if v is None else level(kind, v) for v in cut]
    return {"d0": here.isoformat(), "l": dict(sorted(out.items(), key=lambda kv: (-max(x or 0 for x in kv[1]), kv[0])))} if out else None
