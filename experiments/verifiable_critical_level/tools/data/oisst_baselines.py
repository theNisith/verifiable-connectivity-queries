"""Two climatological baselines for one OISST day (the baseline-choice application).

Source: NOAA OISST v2.1 daily (AVHRR-only), public on the Registry of Open Data on AWS,
  https://noaa-cdr-sea-surface-temp-optimum-interpolation-pds.s3.amazonaws.com/data/v2.1/avhrr/YYYYMM/oisst-avhrr-v02r01.YYYYMMDD.nc
Observation 2024-03-15. Crop 256 x 256 quarter-degree cells, 31.875 S - 31.875 N, 141.125 E - 155.125 W (204.875 E).
Baselines: per-cell 90th percentile (linear interpolation) of 13-17 March in 1982-2011 (fixed) and 1994-2023
(trailing), 150 daily values each, in the stored integer unit of 0.01 degC, rounded half to even.
A cell is kept only if all 211 days are valid there; otherwise all three layers are VOID.

Writes <out>/sst_20240315.i16, p90_fixed.i16, p90_trailing.i16 (int16, row-major, north up, VOID = -32768)
and <out>/sources.csv (file, bytes, SHA-256).

    python oisst_baselines.py <dir with the 211 .nc files> <out dir>
"""
import csv, hashlib, sys
from pathlib import Path
import numpy as np
import netCDF4

VOID = -32768
R0, C0, N = 232, 564, 256  # first latitude row (-31.875) and longitude column (141.125) of the crop


def read(path):
    with netCDF4.Dataset(path) as ds:
        v = ds.variables["sst"]
        v.set_auto_maskandscale(False)
        fill = v.getncattr("_FillValue")
        assert abs(v.getncattr("scale_factor") - 0.01) < 1e-9 and v.getncattr("add_offset") == 0
        lat, lon = ds.variables["lat"][R0:R0 + N], ds.variables["lon"][C0:C0 + N]
        assert abs(lat[0] + 31.875) < 1e-6 and abs(lat[-1] - 31.875) < 1e-6
        assert abs(lon[0] - 141.125) < 1e-6 and abs(lon[-1] - 204.875) < 1e-6
        x = np.asarray(v[0, 0, R0:R0 + N, C0:C0 + N]).astype(np.int32)
        return x, x != fill


def main(src, out):
    src, out = Path(src), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    name = lambda y, d: src / f"oisst-avhrr-v02r01.{y}03{d:02d}.nc"
    files = [name(y, d) for y in range(1982, 2024) for d in range(13, 18)] + [name(2024, 15)]
    with open(out / "sources.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "bytes", "sha256"])
        for p in files:
            b = p.read_bytes()
            w.writerow([p.name, len(b), hashlib.sha256(b).hexdigest()])
    obs, valid = read(name(2024, 15))
    stack = {}
    for y in range(1982, 2024):
        for d in range(13, 18):
            x, v = read(name(y, d))
            stack[(y, d)] = x
            valid &= v
    fixed = np.stack([stack[(y, d)] for y in range(1982, 2012) for d in range(13, 18)])
    trail = np.stack([stack[(y, d)] for y in range(1994, 2024) for d in range(13, 18)])
    assert fixed.shape[0] == trail.shape[0] == 150
    p0 = np.round(np.percentile(fixed, 90, axis=0, method="linear")).astype(np.int32)
    p1 = np.round(np.percentile(trail, 90, axis=0, method="linear")).astype(np.int32)
    for nm, x in (("sst_20240315", obs), ("p90_fixed", p0), ("p90_trailing", p1)):
        y = np.where(valid, x, VOID)[::-1]  # north up
        assert y[valid[::-1]].min() > VOID and y.max() < 32768
        (out / f"{nm}.i16").write_bytes(y.astype("<i2").tobytes())
    print(f"valid cells {int(valid.sum())}; median P1-P0 {np.median((p1 - p0)[valid]) / 100:.2f} degC")


if __name__ == "__main__":
    main(*sys.argv[1:3])
