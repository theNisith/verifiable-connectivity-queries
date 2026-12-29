"""The Oregon question of 15-17 September 2014 on a wider map (preregistration/wider_map_2014.md).

  python tools/run_wider_map.py mur   <workdir> <B|C>   writes ../../paper/query-time-connectivity/data/wider_map/mur_<B|C>.json
  python tools/run_wider_map.py oisst <workdir>         writes .../oisst_B.json
  python tools/run_wider_map.py regions <workdir mur> <workdir oisst>   adds the extent of the shelf cells' warm regions to both files
  python tools/run_wider_map.py summary                 writes .../summary.json (arrival days by the rule of published_claim_2014.md)

mur downloads the source chunks (about 3.4 GB for window B) and builds the layers with tools/data/mur_season.py. The native engine must be
built first (native/README.md); VCL_EXE names another binary.
"""
import csv
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "data")]
EXE = os.environ.get("VCL_EXE", str(HERE.parent / "native" / "vcl_native"))
DATA = HERE.parents[2] / "paper" / "query-time-connectivity" / "data"
OUT = DATA / "wider_map"
DAYS = ("20140915", "20140916", "20140917")
VOID = -32768
WINDOWS = {"B": ((7, 6), (0, 1)), "C": ((7, 6, 5, 4), (8, 9, 0, 1))}  # north to south, west to east
SHELF, OFF = [(929, 1962), (924, 1946), (927, 1981)], [(r, c) for r in (642, 892, 1142) for c in (149, 399, 649)]
MAIN = (OFF[3], SHELF[0])
PAIRS = [MAIN] + [(s, u) for s in OFF for u in SHELF]


def leaves_map(ring, shape):
    """True if the ring uses padding or the outside of the grid."""
    box = [(r << k, (r + 1) << k, c << k, (c + 1) << k) for k, r, c in ring]
    if any(b[1] > shape[0] or b[3] > shape[1] for b in box):
        return True
    return any(p[0] > q[1] or q[0] > p[1] or p[2] > q[3] or q[2] > p[3] for p, q in zip(box, box[1:] + box[:1]))


def levels(work, tag, layers, pairs):
    """Certified levels for SST - P90, checked against labeling, and the ring of the first pair."""
    sst, p90 = layers
    ok = (sst != VOID) & (p90 != VOID)
    names = []
    for n, x in (("a", sst), ("b", p90)):
        names.append(str(work / f"{tag}_{n}.i16"))
        np.where(ok, x, VOID).astype("<i2").tofile(names[-1])
    (work / f"{tag}.pairs").write_text("".join("%d %d %d %d\n" % (*s, *u) for s, u in pairs))
    env = {**os.environ, "VCL_RING_ROOTS": "path"}
    shape = [str(n) for n in sst.shape]
    out = subprocess.run([EXE, "bench", *shape, "3", "block", "1,-1", str(work / f"{tag}.pairs"), *names],
                         capture_output=True, text=True, check=True, env=env).stdout
    q = [json.loads(line) for line in out.splitlines()][1:]
    f = sst.astype(np.int32) - p90
    for b in {r["B"] for r in q}:
        lo, hi = (ndimage.label((f >= b + k) & ok)[0] for k in (0, 1))
        for r, (s, u) in zip(q, pairs):
            if r["B"] == b:
                assert r["ok"] and lo[s] and lo[s] == lo[u] and not (hi[s] and hi[s] == hi[u]), (tag, s, u)
    dump = work / f"{tag}.json"
    (s, u) = pairs[0]
    subprocess.run([EXE, "prove", *shape, "3", str(int(np.ceil(np.log2(max(sst.shape))))), "1,-1", *map(str, (*s, *u)),
                    str(work / f"{tag}.manifest"), str(work / f"{tag}.cert"), *names],
                   check=True, capture_output=True, env={**env, "VCL_DUMP": str(dump)})
    said = subprocess.run([EXE, "verify", str(work / f"{tag}.manifest"), str(work / f"{tag}.cert"), "1,-1", *map(str, (*s, *u))],
                          capture_output=True, text=True).stdout.split()
    assert said == ["ACCEPT", str(q[0]["B"])], said
    ring = json.loads(dump.read_text())["ring"]
    for n in names:
        os.remove(n)
    return dict(B=[r["B"] for r in q], f=[[int(f[s]), int(f[u])] for s, u in pairs], bytes=[r["bytes"] for r in q],
                prove_ms=[round(r["prove_ms"], 1) for r in q], main_ring=ring, main_ring_leaves_map=bool(ring) and leaves_map(ring, sst.shape))


def write(name, shape, res, pairs, cells):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(dict(grid=list(shape), cells=cells, pairs=[[*s, *u] for s, u in pairs], days=res)) + "\n")


def mur(work, win):
    import mur_season as ms
    las, los = WINDOWS[win]
    res = {}
    for la in las:
        for lo in los:
            ms.fetch(work, la, lo, "2014-09-15", "2014-09-17", 8)
            for d in DAYS:
                out = work / f"t_{la}_{lo}"
                if not (out / f"{d}_p90.i16").exists():
                    ms.build(work, la, lo, dt.datetime.strptime(d, "%Y%m%d").date(), out)
                    for extra in ("mean", "sd"):
                        (out / f"{d}_{extra}.i16").unlink()
    dc = 3600 * los.index(1)  # the original map is chunk 7.1, the north-east corner tile
    pairs = [((s[0], s[1] + dc), (u[0], u[1] + dc)) for s, u in PAIRS]
    old = {(r["day"], *(int(r[k]) for k in ("s_row", "s_col", "u_row", "u_col"))): (int(r["f_s"]), int(r["f_u"]))
           for r in csv.DictReader(open(DATA / "published_claim" / "queries.csv")) if r["field"] == "H1"}
    for d in DAYS:
        lay = [np.block([[np.fromfile(work / f"t_{la}_{lo}" / f"{d}_{n}.i16", "<i2").reshape(1799, 3600) for lo in los]
                         for la in las]) for n in ("sst", "p90")]
        res[d] = levels(work, f"{win}_{d}", lay, pairs)
        for (s, u), f in zip(PAIRS, res[d]["f"]):
            assert tuple(f) == old[(d, *s, *u)], "the cells differ from the original run"
        print(win, d, "B", res[d]["B"], "ring leaves the map:", res[d]["main_ring_leaves_map"], flush=True)
        write(f"mur_{win}.json", lay[0].shape, res, PAIRS, "row, column on the original map")


def oisst(work):
    import run_robustness as rr
    rr.LAT = 18.125 + 0.25 * np.arange(144)[::-1]  # north up, 17.95-53.92 N by 179.99-108.00 W
    rr.LON = -179.875 + 0.25 * np.arange(288)
    n, m = len(rr.LAT), len(rr.LON)

    def crop(path):
        import netCDF4
        with netCDF4.Dataset(path) as ds:
            v = ds.variables["sst"]
            v.set_auto_maskandscale(False)
            lat, lon = np.asarray(ds.variables["lat"][:]), np.asarray(ds.variables["lon"][:])
            i, j = int(np.argmin(abs(lat - rr.LAT[-1]))), int(np.argmin(abs(lon - (rr.LON[0] + 360))))
            assert np.allclose(lat[i:i + n][::-1], rr.LAT, atol=1e-4) and np.allclose(lon[j:j + m] - 360, rr.LON, atol=1e-4)
            x = np.asarray(v[0, 0, i:i + n, j:j + m])[::-1].astype(np.int16)
            x[x == v.getncattr("_FillValue")] = VOID
            return x

    rr.crop = crop
    (work / "crops").mkdir(parents=True, exist_ok=True)
    need = sorted(set(DAYS) | {x for d in DAYS for x in rr.reference_days(d)})
    for d in need:
        rr.get((work, d))
    X = {d: np.load(work / "crops" / f"{d}.npy") for d in need}
    old = json.load(open(DATA / "design_tests" / "oisst.json"))

    def cell(lat, lon):
        r = min(range(n), key=lambda k: (round(abs(rr.LAT[k] - lat), 6), k))
        c = min(range(m), key=lambda k: (round(abs(rr.LON[k] - lon), 6), -k))
        return r, c

    off = [cell(a, b) for a in (47.5, 45.0, 42.5) for b in (-142.5, -140.0, -137.5)]
    shelf = [cell(44.63, -124.37), cell(44.679, -124.535), cell(44.6517, -124.1770)]
    pairs = [(cell(45.0, -142.5), shelf[0])] + [(s, u) for s in off for u in shelf]
    assert not old["moved"] and [[rr.LAT[p[0]], rr.LON[p[1]]] for p in pairs[0]] == old["main_pair"]
    res = {}
    for d in DAYS:
        ref = np.stack([X[x] for x in rr.reference_days(d)]).astype(float)
        ref[ref == VOID] = np.nan
        good = np.isfinite(ref).any(axis=0)
        p90 = np.full((n, m), VOID, np.int16)
        p90[good] = np.rint(np.round(np.nanpercentile(ref[:, good], 90, axis=0), 6)).astype(np.int16)
        res[d] = levels(work, f"oisst_{d}", [X[d], p90], pairs)
        print("OISST", d, "B", res[d]["B"], "ring leaves the map:", res[d]["main_ring_leaves_map"], flush=True)
    write("oisst_B.json", (n, m), res, pairs, "row, column on this map")


def regions(mur_work, oi_work):
    """For every shelf cell and day: the connected region of cells >= B + 1 that holds it, with the largest B of its pairs.

    If that region stays off the edge of the original map, no larger map can raise the level of a pair (its cells are all below
    or outside the region's boundary, which is complete). Post hoc, added after the levels were known."""
    import run_robustness as rr
    for name, shape0 in (("mur_B.json", (1799, 3600)), ("oisst_B.json", (72, 144))):  # the original maps
        d0 = json.loads((OUT / name).read_text())
        for d, res in d0["days"].items():
            if name.startswith("mur"):
                sst, p90 = (np.fromfile(mur_work / "t_7_1" / f"{d}_{n}.i16", "<i2").reshape(shape0) for n in ("sst", "p90"))
            else:
                rr.LAT = 36.125 + 0.25 * np.arange(72)[::-1]
                X = {x: np.load(oi_work / "crops" / f"{x}.npy")[:72, 144:] for x in {d, *rr.reference_days(d)}}
                ref = np.stack([X[x] for x in rr.reference_days(d)]).astype(float)
                ref[ref == VOID] = np.nan
                good = np.isfinite(ref).any(axis=0)
                sst, p90 = X[d], np.full(shape0, VOID, np.int16)
                p90[good] = np.rint(np.round(np.nanpercentile(ref[:, good], 90, axis=0), 6)).astype(np.int16)
            ok, f = (sst != VOID) & (p90 != VOID), sst.astype(np.int32) - p90
            res["regions"] = []
            for k, (sr, sc, ur, uc) in enumerate(d0["pairs"]):
                if name.startswith("oisst"):
                    sc, uc = sc - 144, uc - 144
                lab = ndimage.label((f >= res["B"][k] + 1) & ok)[0]
                side = next(((r, c, w) for r, c, w in ((ur, uc, "shelf"), (sr, sc, "offshore")) if not touches(lab, r, c)), None)
                res["regions"].append(side[2] if side else None)
            print(name, d, {w: res["regions"].count(w) for w in ("shelf", "offshore", None)}, flush=True)
        (OUT / name).write_text(json.dumps(d0) + "\n")


def touches(lab, r, c):
    """Does the region of cell (r, c) reach the edge of the map? A cell that is not in any region counts as an enclosed one."""
    k = lab[r, c]
    return bool(k) and bool((lab[0] == k).any() or (lab[-1] == k).any() or (lab[:, 0] == k).any() or (lab[:, -1] == k).any())


def summary():
    from run_robustness import DAYS as SEASON, arrival
    B = {}
    for r in csv.DictReader(open(DATA / "published_claim" / "queries.csv")):
        if r["field"] == "H1":
            B.setdefault((r["main"], *(int(r[k]) for k in ("s_row", "s_col", "u_row", "u_col"))), {})[r["day"]] = int(r["B"])
    mur_b, oi = (json.loads((OUT / f"{n}_B.json").read_text()) for n in ("mur", "oisst"))
    keys = [("1", *MAIN[0], *MAIN[1])] + [("0", *s, *u) for s, u in PAIRS[1:]]
    arr, same = [], 0
    for k, key in enumerate(keys):
        new = dict(B[key])
        for d in DAYS:
            same += new[d] == mur_b["days"][d]["B"][k]
            new[d] = mur_b["days"][d]["B"][k]
        arr.append(arrival([new[d] >= 1 for d in SEASON]))
    old = {x["day"]: x["B"] for x in json.load(open(DATA / "design_tests" / "oisst.json"))["days"]}
    res = dict(cells=mur_b["grid"], times_larger=round(mur_b["grid"][0] * mur_b["grid"][1] / (1799 * 3600), 3), levels=3 * len(keys), levels_unchanged=same,
               arrivals=sorted(set(arr)), max_level=max(max(v["B"]) for v in mur_b["days"].values()),
               main_ring_leaves_map={d: mur_b["days"][d]["main_ring_leaves_map"] for d in DAYS},
               enclosed=sum(x is not None for v in mur_b["days"].values() for x in v["regions"]),
               oisst=dict(cells=oi["grid"], main_unchanged=[old[d] == oi["days"][d]["B"][0] for d in DAYS], max_level=max(max(v["B"]) for v in oi["days"].values()),
                          enclosed=sum(x is not None for v in oi["days"].values() for x in v["regions"]),
                          main_ring_leaves_map={d: oi["days"][d]["main_ring_leaves_map"] for d in DAYS}))
    (OUT / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "mur":
        mur(Path(sys.argv[2]), sys.argv[3])
    elif sys.argv[1] == "oisst":
        oisst(Path(sys.argv[2]))
    elif sys.argv[1] == "regions":
        regions(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "summary":
        summary()
