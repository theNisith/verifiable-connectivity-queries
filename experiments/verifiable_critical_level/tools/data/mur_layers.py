"""Build the committed layers from the chunks fetched by mur_fetch.py.

  python tools/data/mur_layers.py <workdir> <lat_chunk> <lon_chunk> <YYYY-MM-DD> <outdir> [p90] [p50] [prev]

Writes raw little-endian int16 rasters, 1799 x 3600, north up, VOID = -32768:
  sst_<YYYYMMDD>.i16   the target day as stored (0.001 K units);
  p90_<MMDD>.i16       per-cell 90th percentile of the 80 climatology samples (the same 5-day chunk in
                       2003-2019, target year excluded), ignoring missing samples, rounded, void where the
                       target day is void;
  p50_<MMDD>.i16       the same with the 50th percentile (multilayer experiment);
  sst_<previous day>.i16  the day before the target, from the same chunk (multilayer experiment).
Defaults build only sst and p90, the two layers of the heatwave workloads.
"""
import datetime as dt
import glob
import os
import sys

import numpy as np

D0 = dt.date(2002, 6, 1)
R, C = 1799, 3600

if __name__ == "__main__":
    workdir, la, lo, target, outdir = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), dt.date.fromisoformat(sys.argv[4]), sys.argv[5]
    want = set(sys.argv[6:]) or {"p90"}
    os.makedirs(outdir, exist_ok=True)
    ti = (target - D0).days
    tc, k = ti // 5, ti % 5
    tgt_chunk = np.load(os.path.join(workdir, f"c_{tc}_{la}_{lo}.npy"))
    tgt = tgt_chunk[k]
    files = [f for f in sorted(glob.glob(os.path.join(workdir, f"c_*_{la}_{lo}.npy"))) if os.path.basename(f) != f"c_{tc}_{la}_{lo}.npy"]
    stack = np.stack([np.load(f, mmap_mode="r") for f in files]).reshape(-1, R, C)
    print("climatology samples", stack.shape[0], flush=True)
    np.ascontiguousarray(tgt[::-1]).astype("<i2").tofile(os.path.join(outdir, f"sst_{target:%Y%m%d}.i16"))
    for q in (90, 50):
        if f"p{q}" not in want:
            continue
        clim = np.empty((R, C), np.int16)
        for r0 in range(0, R, 100):
            blk = stack[:, r0:r0 + 100].astype(np.float32)
            blk[blk == -32768] = np.nan
            p = np.nanpercentile(blk, q, axis=0)
            clim[r0:r0 + 100] = np.where(np.isnan(p), -32768, np.round(p)).astype(np.int16)
        clim[tgt == -32768] = -32768
        np.ascontiguousarray(clim[::-1]).astype("<i2").tofile(os.path.join(outdir, f"p{q}_{target:%m%d}.i16"))
    if "prev" in want:
        assert k > 0, "previous day lies in another chunk"
        prev = target - dt.timedelta(days=1)
        np.ascontiguousarray(tgt_chunk[k - 1][::-1]).astype("<i2").tofile(os.path.join(outdir, f"sst_{prev:%Y%m%d}.i16"))
