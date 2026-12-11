"""Case 10, step 1: compute the Nino 3.4 index from NOAA ERSST v5 (NetCDF), 1950-2025.

Input : sst.mnmean.nc, monthly 2-degree SST since 1854 (NOAA PSL, public domain, ~170 MB)
Output: data/nino34_ersst_v5_1950_2025.csv with year, month, sst_c, anom_c, oni_c

* anom_c: SST minus the 1991-2020 mean of the same calendar month
* oni_c : centred 3-month running mean of anom_c (the Oceanic Nino Index); empty at the two ends

NOAA CPC computes ONI against a 30-year base that moves every 5 years, so values before ~2005
differ from CPC's table by up to a few tenths of a degree; from 2006 on the base is the same.

    python c10_nino34/build_index.py --netcdf ~/Downloads/sst.mnmean.nc
    python c10_nino34/build_index.py --download          # fetches the file first
"""

from __future__ import annotations

import argparse
import csv
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA  # noqa: E402

URL = "https://downloads.psl.noaa.gov/Datasets/noaa.ersst.v5/sst.mnmean.nc"
OUT = DATA / "nino34_ersst_v5_1950_2025.csv"


def monthly_nino34(nc: Path):
    """Area-weighted mean SST over 5S-5N, 170W-120W for every month in the file."""
    with rasterio.open(f'NETCDF:"{nc}":sst') as src:
        t = src.transform  # 2-degree cells, longitudes 0..358 E, latitudes 88..-88 N
        lons = t.c + t.a * (np.arange(src.width) + 0.5)
        lats = t.f + t.e * (np.arange(src.height) + 0.5)
        cols = np.where((lons >= 190) & (lons <= 240))[0]
        rows = np.where((lats >= -5) & (lats <= 5))[0]
        w = np.cos(np.radians(lats[rows]))[:, None] * np.ones(len(cols))
        win = rasterio.windows.Window(cols[0], rows[0], len(cols), len(rows))
        series = []
        for band in range(1, src.count + 1):
            days = int(float(src.tags(band)["NETCDF_DIM_time"]))
            when = date(1800, 1, 1) + timedelta(days=days)
            a = src.read(band, window=win, masked=True)
            series.append((when.year, when.month, float((a * w).sum() / w[~a.mask].sum())))
    return series


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--netcdf", type=Path)
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--first", type=int, default=1950)
    ap.add_argument("--last", type=int, default=2025)
    a = ap.parse_args()
    nc = a.netcdf
    if a.download:
        nc = Path.home() / ".cache" / "geonexus-cases" / "sst.mnmean.nc"
        nc.parent.mkdir(parents=True, exist_ok=True)
        if not nc.exists():
            print("downloading", URL)
            urllib.request.urlretrieve(URL, nc)
    if nc is None:
        raise SystemExit("give --netcdf PATH or --download")
    series = [s for s in monthly_nino34(nc) if a.first <= s[0] <= a.last]
    sst = np.array([s[2] for s in series])
    months = np.array([s[1] for s in series])
    years = np.array([s[0] for s in series])
    base = (years >= 1991) & (years <= 2020)
    clim = {m: sst[base & (months == m)].mean() for m in range(1, 13)}
    anom = np.array([v - clim[m] for v, m in zip(sst, months, strict=False)])
    oni = np.convolve(anom, np.ones(3) / 3, mode="same")
    oni[0] = oni[-1] = np.nan
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year", "month", "sst_c", "anom_c", "oni_c"])
        for (y, m, v), d, o in zip(series, anom, oni, strict=False):
            w.writerow([y, m, f"{v:.3f}", f"{d:.3f}", "" if np.isnan(o) else f"{o:.2f}"])
    print(
        f"wrote {OUT} ({len(series)} months, {series[0][0]}-{series[0][1]:02d} to {series[-1][0]}-{series[-1][1]:02d})"
    )


if __name__ == "__main__":
    main()
