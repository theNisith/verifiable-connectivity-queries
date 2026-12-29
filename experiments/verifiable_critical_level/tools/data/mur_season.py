"""Four layers per day for a season of MUR SST: the day, P90, the mean, and the standard deviation (published-claim test).

  python tools/data/mur_season.py fetch <workdir> <lat_chunk> <lon_chunk> <first day> <last day> [threads=16]
  python tools/data/mur_season.py build <workdir> <lat_chunk> <lon_chunk> <day> <outdir>

fetch saves, still compressed, the chunks of the public store s3://mur-sst/zarr-v1 (analysed_sst, 5 days x 1799 x 3600)
that hold the target days, and for every reference year 2003-2019 except the target year the chunks that hold the same
calendar dates. build writes <outdir>/<YYYYMMDD>_{sst,p90,mean,sd}.i16: little-endian int16, 1799 x 3600, north up,
units of 0.001 K, VOID = -32768 where the day is void. The reference samples of a day are the 80 values of its 16
reference chunks, as in mur_layers.py. The percentile (linear interpolation) and the mean are rounded in integer
arithmetic, ties to even, so the layers do not depend on the NumPy version; the standard deviation uses n - 1.
"""
import datetime as dt
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numcodecs
import numpy as np

BASE = "https://mur-sst.s3.us-west-2.amazonaws.com/zarr-v1/analysed_sst/"
D0 = dt.date(2002, 6, 1)  # first day of the store's time axis
R, C, VOID = 1799, 3600, -32768
YEARS = range(2003, 2020)
LAYERS = ("sst", "p90", "mean", "sd")


def days(first, last):
    a, b = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    return [a + dt.timedelta(days=k) for k in range((b - a).days + 1)]


def chunk_of(day):
    return divmod((day - D0).days, 5)  # chunk number, index in the chunk


def reference_chunks(day):
    return [chunk_of(day.replace(year=y))[0] for y in YEARS if y != day.year]


def fetch(work, la, lo, first, last, threads=16):
    work.mkdir(parents=True, exist_ok=True)
    need = sorted({c for d in days(first, last) for c in [chunk_of(d)[0], *reference_chunks(d)]})

    def one(t):
        p = work / f"{t}.{la}.{lo}"
        if not p.exists():
            with urllib.request.urlopen(BASE + p.name, timeout=300) as r:
                b = r.read()
            q = p.with_suffix(".part")
            q.write_bytes(b)
            q.rename(p)
        return p.stat().st_size

    with ThreadPoolExecutor(threads) as ex:
        size = sum(ex.map(one, need))
    print(f"{len(need)} chunks, {size / 1e9:.2f} GB compressed")


def load(work, t, la, lo):
    return np.frombuffer(numcodecs.Blosc().decode((work / f"{t}.{la}.{lo}").read_bytes()), "<i2").reshape(5, R, C)


def half_even(num, den):
    """num / den rounded to the nearest integer, ties to even; integers, den > 0."""
    q, r = np.divmod(2 * num + den, 2 * den)
    return q - ((r == 0) & (q % 2 != 0))


def climatology(x):
    """P90, mean, and standard deviation (int64) of samples x of shape (n, cells), void samples ignored."""
    n = np.count_nonzero(x != VOID, axis=0).astype(np.int64)
    s = np.sort(x.T, axis=1).astype(np.int64)  # void samples come first
    some = np.maximum(n, 2)
    h = 9 * (some - 1)
    k, cell, first = h // 10, np.arange(len(s)), x.shape[0] - some
    lo, hi = s[cell, first + k], s[cell, first + np.minimum(k + 1, some - 1)]
    p90 = half_even(10 * lo + h % 10 * (hi - lo), 10)
    s[s == VOID] = 0
    total, squares = s.sum(1), (s * s).sum(1)
    mean = half_even(total, some)
    sd = np.rint(np.sqrt((some * squares - total * total) / (some * (some - 1)))).astype(np.int64)
    return p90, mean, sd, n >= 2


def build(work, la, lo, day, out, block=60):
    out.mkdir(parents=True, exist_ok=True)
    t, i = chunk_of(day)
    sst = load(work, t, la, lo)[i]
    ref = [load(work, c, la, lo) for c in reference_chunks(day)]
    res = {"sst": sst.copy(), **{k: np.full((R, C), VOID, "<i2") for k in LAYERS[1:]}}
    for r0 in range(0, R, block):
        rows = slice(r0, min(r0 + block, R))
        land = (sst[rows] == VOID).ravel()
        x = np.concatenate([a[:, rows].reshape(5, -1)[:, ~land] for a in ref])
        *stats, ok = climatology(x)
        assert ok.all(), "an ocean cell has fewer than two reference samples"
        for name, v in zip(LAYERS[1:], stats):
            assert v.min(initial=0) > VOID and v.max(initial=0) <= 32767
            z = np.full(land.size, VOID, "<i2")
            z[~land] = v
            res[name][rows] = z.reshape(-1, C)
    for name, a in res.items():
        np.ascontiguousarray(a[::-1]).astype("<i2").tofile(out / f"{day:%Y%m%d}_{name}.i16")


if __name__ == "__main__":
    cmd, work, la, lo = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    if cmd == "fetch":
        fetch(work, la, lo, sys.argv[5], sys.argv[6], *map(int, sys.argv[7:]))
    else:
        build(work, la, lo, dt.date.fromisoformat(sys.argv[5]), Path(sys.argv[6]))
