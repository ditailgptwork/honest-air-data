"""Pollen: request, zipped NetCDF as CAMS writes it, local-day means, levels, what goes out."""
import datetime as dt
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import pollen as P  # noqa: E402

U = dt.timezone.utc
base = dt.datetime(2027, 1, 20, tzinfo=U)
assert P.expected_base(dt.datetime(2027, 1, 20, 9, 0, tzinfo=U)) == base - dt.timedelta(days=1)
assert P.expected_base(dt.datetime(2027, 1, 20, 10, 20, tzinfo=U)) == base
assert P.request(base)["variable"] == ["alder_pollen", "hazel_pollen"] and P.request(base.replace(month=11))["variable"] == []
assert set(P.request(base.replace(month=5))["variable"]) == {"birch_pollen", "grass_pollen", "olive_pollen"}
assert [P.level("alder", x) for x in (None, 0.4, 0.6, 10.4, 10.6, 69, 70, 249, 250)] == [0, 0, 1, 1, 2, 2, 3, 3, 4]
assert [P.level("olive", x) for x in (50, 51, 200, 201, 5000)] == [1, 2, 2, 3, 3]
assert all(len(v) in (3, 4) and list(v) == sorted(v) for v in P.SCALE.values())

lats, lons = np.arange(71.95, 30, -0.1), np.concatenate([np.arange(335.05, 360, 0.1), np.arange(0.05, 45, 0.1)])
hours = np.arange(0, 94, 3)
a = np.zeros((len(hours), 1, len(lats), len(lons)), "float32")
i, j = np.abs(lats - 48.0).argmin(), np.abs(lons - 7.85).argmin()  # Freiburg
a[:, 0, i, j] = np.where(hours < 23, 6.0, np.where(hours < 47, 90.0, 300.0))
k = np.abs(lons - (360 - 6.0)).argmin()  # Seville, west of Greenwich
a[:, 0, np.abs(lats - 37.4).argmin(), k] = 2.0
ds = xr.Dataset({"apg_conc": (("time", "level", "latitude", "longitude"), a, {"species": "Alder pollen grain", "units": "grains/m3"}),
                 "hpg_conc": (("time", "level", "latitude", "longitude"), a * 0 + 0.2, {"species": "Hazel pollen grain", "units": "grains/m3"})},
                coords={"time": ("time", hours.astype(float), {"units": "hours", "long_name": "FORECAST time from 20270120"}),
                        "level": [0.0], "latitude": lats, "longitude": lons})
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "ENS_FORECAST.nc"
    ds.to_netcdf(f)
    z = Path(d) / "pollen.zip"
    with zipfile.ZipFile(z, "w") as w:
        w.write(f, f.name)
    fields = P.read(z, base)
assert sorted(fields) == ["alder", "hazel"]
places = [{"id": "freiburg", "lat": 48.0, "lon": 7.85, "tz": "Europe/Berlin"}, {"id": "seville", "lat": 37.4, "lon": -6.0, "tz": "Europe/Madrid"},
          {"id": "oslo", "lat": 59.9, "lon": 10.7, "tz": "Europe/Oslo"}, {"id": "seoul", "lat": 37.5, "lon": 127.0, "tz": "Asia/Seoul"}]
got = P.daily(fields, places, base)
assert sorted(got) == ["freiburg", "oslo", "seville"] and got["oslo"]["v"] == {}
assert got["freiburg"]["d0"] == "2027-01-20" and [P.level("alder", v) for v in got["freiburg"]["v"]["alder"][:3]] == [1, 3, 4]
assert "hazel" not in got["freiburg"]["v"] and got["seville"]["v"]["alder"][0] == 2.0
cache = {"base": "2027-01-20T00:00:00Z", "asked": sorted(got), "places": got}
now = dt.datetime(2027, 1, 20, 12, tzinfo=U)
assert P.today(cache, places[0], now) == {"d0": "2027-01-20", "l": {"alder": [1, 3, 4]}}
nxt = P.today(cache, places[0], now + dt.timedelta(days=1))
assert nxt["d0"] == "2027-01-21" and nxt["l"]["alder"][:2] == [3, 4]
assert P.today(cache, places[0], now, limits=("forecast",)) is None and P.today(cache, places[2], now) is None
assert P.today(cache, places[0], now + dt.timedelta(hours=60)) is None and P.today(None, places[0], now) is None
assert json.loads(json.dumps(cache)) == cache
print("pollen ok")
