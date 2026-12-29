"""Robustness of the published-claim test (parts A to C of preregistration/design_tests_2026.md).

  python tools/run_robustness.py shift <published_claim dir> <out.json>
  python tools/run_robustness.py oisst <work dir> <out.json>                    fetches about 4 GB, keeps only the crop
  python tools/run_robustness.py coarse <layers dir of the claim run> <published_claim dir> <out.json>

Needs NumPy, SciPy, and netCDF4 (part oisst), and the compiled engine native/vcl_native.
"""
import csv
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent.parent
EXE = Path(os.environ.get("VCL_EXE", HERE / "native" / "vcl_native"))
VOID, ROWS, COLS = -32768, 1799, 3600
S, U = (892, 149), (929, 1962)
DAYS = [(dt.date(2014, 6, 1) + dt.timedelta(days=k)).strftime("%Y%m%d") for k in range(153)]
SHIFTS = [round(-0.4 + 0.1 * k, 1) for k in range(9)]  # degC
FACTORS = (2, 4, 8, 16, 32)


def arrival(joined):
    """First day of the first run of five joined days that does not start on the first day."""
    k = 0
    while k < len(joined):
        n = k
        while n < len(joined) and joined[n]:
            n += 1
        if n - k >= 5 and k > 0:
            return DAYS[k]
        k = max(n, k + 1)
    return None


def outcome(levels, unit, shifts=SHIFTS):
    """unit: stored units per degC. Joined after a shift d: B >= 1 + d."""
    res = []
    for d in shifts:
        j = [b is not None and b >= 1 + round(d * unit) for b in levels]
        a = arrival(j)
        res.append(dict(shift=d, arrival=a, joined=sum(j), joined_before_0914=sum(j[:DAYS.index("20140914")]),
                        supported=a is not None and "20140911" <= a <= "20140917"))
    return res


def count_days(items):
    c = {}
    for x in items:
        c[str(x)] = c.get(str(x), 0) + 1
    return dict(sorted(c.items()))


def shift(claim, out):
    B, P = {}, {}
    for r in csv.DictReader(open(claim / "queries.csv")):
        if r["field"] == "H1":
            if r["main"] == "1":
                B[r["day"]] = int(r["B"])
            else:
                P.setdefault((r["s_row"], r["s_col"], r["u_row"], r["u_col"]), {})[r["day"]] = int(r["B"])
    main = [B[d] for d in DAYS]
    pairs = {k: outcome([v[d] for d in DAYS], 1000) for k, v in P.items()}
    fine = outcome(main, 1000, [round(-0.5 + 0.001 * k, 3) for k in range(1001)])
    steps = [dict(shift=a["shift"], arrival=a["arrival"]) for z, a in zip([None, *fine], fine) if z is None or z["arrival"] != a["arrival"]]
    json.dump(dict(main=outcome(main, 1000), changes=steps, pairs=len(pairs),
                   pair_arrivals={str(d): count_days(v[k]["arrival"] for v in pairs.values()) for k, d in enumerate(SHIFTS)}),
              open(out, "w"), indent=1)


# ---------------------------------------------------------------------------------------------------------- OISST
BASE = "https://noaa-cdr-sea-surface-temp-optimum-interpolation-pds.s3.amazonaws.com/data/v2.1/avhrr/"
D0 = dt.date(2002, 6, 1)
LAT, LON = 36.125 + 0.25 * np.arange(72)[::-1], -143.875 + 0.25 * np.arange(144)  # north up


def crop(path):
    import netCDF4
    with netCDF4.Dataset(path) as ds:
        v = ds.variables["sst"]
        v.set_auto_maskandscale(False)
        assert abs(v.getncattr("scale_factor") - 0.01) < 1e-9 and v.getncattr("add_offset") == 0
        lat, lon = np.asarray(ds.variables["lat"][:]), np.asarray(ds.variables["lon"][:])
        i, j = int(np.argmin(abs(lat - LAT[-1]))), int(np.argmin(abs(lon - (LON[0] + 360))))
        assert np.allclose(lat[i:i + 72][::-1], LAT, atol=1e-4) and np.allclose(lon[j:j + 144] - 360, LON, atol=1e-4)
        x = np.asarray(v[0, 0, i:i + 72, j:j + 144])[::-1].astype(np.int16)
        x[x == v.getncattr("_FillValue")] = VOID
        return x


def get(a):
    work, day = a
    p = work / "crops" / f"{day}.npy"
    if not p.exists():
        name = f"oisst-avhrr-v02r01.{day}.nc"
        t = work / name
        with urllib.request.urlopen(f"{BASE}{day[:6]}/{name}", timeout=300) as r:
            b = r.read()
        t.write_bytes(b)
        np.save(p, crop(t))
        (work / "crops" / f"{day}.sha256").write_text(hashlib.sha256(b).hexdigest())
        t.unlink()


def reference_days(day):
    """The five days of the MUR store's chunk that holds the same calendar date, in 2003-2019 without 2014."""
    d, res = dt.datetime.strptime(day, "%Y%m%d").date(), []
    for y in range(2003, 2020):
        if y != 2014:
            t = (d.replace(year=y) - D0).days // 5 * 5
            res += [(D0 + dt.timedelta(days=t + k)).strftime("%Y%m%d") for k in range(5)]
    return res


def nearest(lat, lon):
    # ties toward north and east: rows run south, columns run east
    r = min(range(72), key=lambda k: (round(abs(LAT[k] - lat), 6), k))
    c = min(range(144), key=lambda k: (round(abs(LON[k] - lon), 6), -k))
    return r, c


def nearest_valid(ok, p):
    if ok[p]:
        return p
    r, c = np.nonzero(ok)
    k = np.lexsort((c, r, (r - p[0]) ** 2 + (c - p[1]) ** 2))[0]
    return int(r[k]), int(c[k])


def levels(sst, p90, pairs):
    """Certified levels of SST - P90 (None if an end is void), checked against labeling at B and B + 1."""
    ok = (sst != VOID) & (p90 != VOID)
    f = sst.astype(np.int64) - p90
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for n, x in (("a", sst), ("b", p90)):
            np.where(ok, x, VOID).astype("<i2").tofile(t / n)
        (t / "p").write_text("".join("%d %d %d %d\n" % (*s, *u) for s, u in pairs))
        o = subprocess.run([str(EXE), "bench", *map(str, sst.shape), "3", "block", "1,-1", str(t / "p"), str(t / "a"), str(t / "b")],
                           capture_output=True, text=True, check=True).stdout
    q = [json.loads(l) for l in o.splitlines()][1:]
    for r, (s, u) in zip(q, pairs):
        assert r["ok"]
        if ok[s] and ok[u] and r["B"] > -10**6:
            a, b = (ndimage.label((f >= r["B"] + k) & ok)[0] for k in (0, 1))
            assert a[s] and a[s] == a[u] and not (b[s] and b[s] == b[u])
    return q


def oisst(work, out):
    (work / "crops").mkdir(parents=True, exist_ok=True)
    need = sorted(set(DAYS) | {x for d in DAYS for x in reference_days(d)})
    with ProcessPoolExecutor(12) as ex:
        list(ex.map(get, [(work, d) for d in need], chunksize=8))
    X = {d: np.load(work / "crops" / f"{d}.npy") for d in need}
    # digest of the sources: SHA-256 over the sorted lines "day sha256"
    src = "".join(f"{d} {(work / 'crops' / f'{d}.sha256').read_text()}\n" for d in need)
    off = [nearest(a, b) for a in (47.5, 45.0, 42.5) for b in (-142.5, -140.0, -137.5)]
    shelf = [nearest(44.63, -124.37), nearest(44.679, -124.535), nearest(44.6517, -124.1770)]
    main = (nearest(45.0, -142.5), nearest(44.63, -124.37))
    pairs = [main] + [(s, u) for s in off for u in shelf]
    ok = np.all([X[d] != VOID for d in DAYS], axis=0)
    moved = {str(p): nearest_valid(ok, p) for q in pairs for p in q if not ok[p]}
    pairs = [(nearest_valid(ok, s), nearest_valid(ok, u)) for s, u in pairs]
    L, fs, fu = [], [], []
    for d in DAYS:
        ref = np.stack([X[x] for x in reference_days(d)]).astype(float)
        ref[ref == VOID] = np.nan
        good = np.isfinite(ref).any(axis=0)
        p90 = np.full(ok.shape, VOID, np.int16)
        p90[good] = np.rint(np.round(np.nanpercentile(ref[:, good], 90, axis=0), 6)).astype(np.int16)
        q = levels(X[d], p90, pairs)
        L.append([r["B"] for r in q])
        fs.append(int(X[d][pairs[0][0]]) - int(p90[pairs[0][0]]))
        fu.append(int(X[d][pairs[0][1]]) - int(p90[pairs[0][1]]))
    L = np.array(L)
    po = [outcome([int(x) for x in L[:, k]], 100) for k in range(1, L.shape[1])]
    json.dump(dict(files=len(need), sources_sha256=hashlib.sha256(src.encode()).hexdigest(), grid=[72, 144], moved=moved,
                   main_pair=[[float(LAT[r]), float(LON[c])] for r, c in pairs[0]], main=outcome([int(x) for x in L[:, 0]], 100),
                   pair_arrivals={str(d): count_days(v[k]["arrival"] for v in po) for k, d in enumerate(SHIFTS)},
                   days=[dict(day=d, B=int(L[k, 0]), f_s=fs[k], f_u=fu[k]) for k, d in enumerate(DAYS)]), open(out, "w"), indent=1)


# --------------------------------------------------------------------------------------------------- wrong servers
def coarsen(x, f, how):
    R, C = -(-ROWS // f), -(-COLS // f)
    if how == "every":
        r, c = np.minimum(np.arange(R) * f + f // 2, ROWS - 1), np.minimum(np.arange(C) * f + f // 2, COLS - 1)
        return x[np.ix_(r, c)]
    y = np.full((R * f, C * f), np.nan, np.float32)
    y[:ROWS, :COLS] = np.where(x == VOID, np.nan, x)
    y = y.reshape(R, f, C, f)
    n = np.isfinite(y).sum(axis=(1, 3))
    t = np.nansum(y, axis=(1, 3), dtype=np.float64)
    return np.where(n > 0, np.rint(t / np.maximum(n, 1)), VOID).astype(np.int16)


def level8(f, ok, s, u):
    """Exact level with 8 neighbors: binary search over labelings."""
    e = np.ones((3, 3), int)

    def joined(t):
        a = ndimage.label((f >= t) & ok, e)[0]
        return a[s] and a[s] == a[u]
    lo, hi = -40000, min(int(f[s]), int(f[u]))
    while lo < hi:
        m = (lo + hi + 1) // 2
        lo, hi = (m, hi) if joined(m) else (lo, m - 1)
    return lo


def coarse_day(a):
    d, day = a
    x, p = (np.fromfile(d / f"{day}_{k}.i16", "<i2").reshape(ROWS, COLS) for k in ("sst", "p90"))
    res = {}
    for how in ("mean", "every"):
        for f in FACTORS:
            X, P = coarsen(x, f, how), coarsen(p, f, how)
            ok = (X != VOID) & (P != VOID)
            s, u = (nearest_valid(ok, (q[0] // f, q[1] // f)) for q in (S, U))
            res[f"{how}{f}"] = levels(X, P, [(s, u)])[0]["B"]
    res["full8"] = level8(x.astype(np.int64) - p, (x != VOID) & (p != VOID), S, U)
    return res


def coarse(d, claim, out):
    with ProcessPoolExecutor(4) as ex:
        rows = list(ex.map(coarse_day, [(d, day) for day in DAYS]))
    B = {k: {r["day"]: int(r["B"]) for r in csv.DictReader(open(claim / "queries.csv")) if r["main"] == "1" and r["field"] == k} for k in ("H1", "A")}
    for r, day in zip(rows, DAYS):
        r["mean_for_p90"] = B["A"][day]
    true = [B["H1"][x] for x in DAYS]
    res = {}
    for k in rows[0]:
        b = [r[k] for r in rows]
        e = [abs(x - y) / 1000 for x, y in zip(b, true)]
        res[k] = dict(arrival=arrival([x >= 1 for x in b]), wrong_days=[d for d, x, y in zip(DAYS, b, true) if (x >= 1) != (y >= 1)],
                      wrong_level_days=sum(x != y for x, y in zip(b, true)), median_error=float(np.median(e)), max_error=max(e), levels=b)
    json.dump(dict(true_arrival=arrival([x >= 1 for x in true]), servers=res), open(out, "w"), indent=1)


if __name__ == "__main__":
    a = list(map(Path, sys.argv[2:]))
    dict(shift=shift, oisst=oisst, coarse=coarse)[sys.argv[1]](*a)
