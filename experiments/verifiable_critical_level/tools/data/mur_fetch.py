"""Download the MUR SST v4.1 chunks needed for one target day and its climatology.

  python tools/data/mur_fetch.py <workdir> <lat_chunk> <lon_chunk> <YYYY-MM-DD>

Reads the public Zarr store s3://mur-sst/zarr-v1 over HTTPS (analysed_sst, chunks of 5 days x 1799 x 3600,
Blosc-compressed int16 in units of 0.001 K relative to the store's offset, -32768 = land/missing). Saves each
chunk as <workdir>/c_<time_chunk>_<lat_chunk>_<lon_chunk>.npy: the target day's chunk and, for every year
2003-2019 except the target year, the chunk holding the same calendar day (5 days each, 80 samples in all).
Paper windows: lat chunk 7 = about 35.9-53.9 N; lon chunk 1 = about 144.0-108.0 W (2015-08-15, development)
and lon chunk 3 = about 72.0-36.0 W (2012-07-15, held out).
"""
import datetime as dt
import os
import sys
import urllib.request

import numcodecs
import numpy as np

BASE = "https://mur-sst.s3.us-west-2.amazonaws.com/zarr-v1/"
D0 = dt.date(2002, 6, 1)  # first day of the store's time axis
blosc = numcodecs.Blosc()


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as r:
        return r.read()


def chunk(workdir, t, la, lo):
    fn = os.path.join(workdir, f"c_{t}_{la}_{lo}.npy")
    if os.path.exists(fn):
        return np.load(fn)
    a = np.frombuffer(blosc.decode(get(f"analysed_sst/{t}.{la}.{lo}")), dtype="<i2").reshape(5, 1799, 3600)
    np.save(fn, a)
    return a


def times(t):
    return np.frombuffer(blosc.decode(get(f"time/{t}")), dtype="<i8")


if __name__ == "__main__":
    workdir, la, lo, target = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), dt.date.fromisoformat(sys.argv[4])
    os.makedirs(workdir, exist_ok=True)
    ti = (target - D0).days
    tc = ti // 5
    print("target chunk", tc, "index in chunk", ti % 5, "times", times(tc).tolist(), flush=True)
    chunk(workdir, tc, la, lo)
    for y in range(2003, 2020):
        if y == target.year:
            continue
        c = (target.replace(year=y) - D0).days // 5
        chunk(workdir, c, la, lo)
        print("climatology", y, "chunk", c, flush=True)
