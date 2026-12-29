"""Added test: queries between monitoring stations (plan in preregistration/station_queries_2026.md).

  python tools/run_station_queries.py <layer dir from mur_window.py> <activestations.xml> <outdir> <stations|S|L|check|summary>

Steps: `stations` picks and groups the stations, `S` and `L` run the engine, `check` compares every level with SciPy
component labeling, `summary` writes station_queries.json.
"""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numcodecs
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent.parent
NATIVE = HERE / "native"
BOTTOM = -(2**31)  # the engine's code for 'joined at no level'
VOID, MBIT = -32768, 50
SHAPE = {"A": (1799, 3600), "D": (14392, 14400)}
# first row of each map as an index of MUR's latitude axis (rows run south), first column as an index of its longitude axis
TOP = {"A": 7 * 1799 + 1798, "D": 8 * 1799 + 1798}
LEFT = {"A": 1 * 3600, "D": 8 * 3600}


def layers(src, w):
    return [np.memmap(src / f"{w}_{n}.i16", "<i2", "r").reshape(SHAPE[w]) for n in ("sst", "p90")]


def cell(w, lat, lon):
    i, j = round((lat + 89.99) / 0.01), round((lon + 179.99) / 0.01)
    return TOP[w] - i, (j - LEFT[w]) % 36000


def latlon(w, r, c):
    return -89.99 + 0.01 * (TOP[w] - np.asarray(r)), -179.99 + 0.01 * ((np.asarray(c) + LEFT[w]) % 36000)


def unit(lat, lon):
    a, o = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(a) * np.cos(o), np.cos(a) * np.sin(o), np.sin(a)], -1)


def stations(src, xml, out):
    sst, _ = layers(src, "D")
    ocean = np.asarray(sst) != VOID
    edge = ~ocean
    inner = edge[1:-1, 1:-1] & edge[:-2, 1:-1] & edge[2:, 1:-1] & edge[1:-1, :-2] & edge[1:-1, 2:]
    edge[1:-1, 1:-1] &= ~inner  # land cells next to water (or on the border of the map)
    tree = cKDTree(unit(*latlon("D", *np.nonzero(edge))))
    rows, dropped = [], []
    for s in sorted((e.attrib for e in ET.parse(xml).getroot()), key=lambda a: a["id"]):
        if s["type"] not in ("buoy", "tao"):
            continue
        lat, lon = float(s["lat"]), float(s["lon"])
        d = 6371.0 * 2 * np.arcsin(min(1.0, tree.query(unit(lat, lon))[0] / 2))
        rec = dict(id=s["id"], name=s["name"], type=s["type"], lat=lat, lon=lon, land_km=round(float(d), 1))
        for w in ("A", "D"):
            r, c = cell(w, lat, lon)
            if not (0 <= r < SHAPE[w][0] and 0 <= c < SHAPE[w][1]):
                continue
            x = layers(src, w)
            r0, c0 = max(0, r - 3), max(0, c - 3)
            ok = np.all([y[r0:r + 4, c0:c + 4] != VOID for y in x], axis=0)
            p = np.argwhere(ok) + (r0, c0)
            if not len(p):
                dropped.append((w, s["id"])); continue
            q = p[np.argmin(((p - (r, c)) ** 2).sum(1))]
            if any(o.get(w) == q.tolist() for o in rows):
                dropped.append((w, s["id"] + " same cell")); continue
            rec[w] = q.tolist()
        if "A" in rec or "D" in rec:
            rows.append(rec)
    for r in rows:
        r["group"] = "coastal" if r["land_km"] <= 50 else "offshore" if r["land_km"] >= 100 else "between"
    (out / "stations.json").write_text(json.dumps(dict(stations=rows, dropped=dropped), indent=0))
    for w in ("A", "D"):
        off = [r for r in rows if w in r and r["group"] == "offshore"]
        near = [r for r in rows if w in r and r["group"] == "coastal"]
        pairs = [(a, b) for a in off for b in near]
        if w == "D":
            pick = np.random.default_rng(2029).choice(len(pairs), 200, replace=False)
            pairs = [pairs[i] for i in pick]
        name = "S" if w == "A" else "L"
        (out / f"{name}_pairs.txt").write_text("".join("%d %d %d %d\n" % (*a[w], *b[w]) for a, b in pairs))
        (out / f"{name}_ids.txt").write_text("".join(f"{a['id']} {b['id']}\n" for a, b in pairs))
        print(name, "offshore", len(off), "coastal", len(near), "pairs", len(pairs))


def bench(src, out, name, w, fmt, tag, env=None):
    cmd = [str(NATIVE / "vcl_native"), "bench", *map(str, SHAPE[w]), "3", fmt, "1,-1", str(out / f"{name}_pairs.txt"),
           str(src / f"{w}_sst.i16"), str(src / f"{w}_p90.i16")]
    with open(out / f"{name}_{tag}.jsonl", "w") as fo:
        subprocess.run(cmd, stdout=fo, check=True, env={**os.environ, **(env or {})})


def ordering(src, out):
    a, b = (np.asarray(x).astype(np.int32) for x in layers(src, "A"))
    f = np.where((a != VOID) & (b != VOID), a - b, VOID)
    assert abs(f[f != VOID]).max() < 32768
    f.astype("<i2").tofile(out / "tmp_field.i16")
    with open(out / "S_krt.jsonl", "w") as fo:
        subprocess.run([str(NATIVE / "krt_baseline"), *map(str, SHAPE["A"]), "4", str(out / "S_pairs.txt"), str(out / "tmp_field.i16")],
                       stdout=fo, check=True)
    (out / "tmp_field.i16").unlink()


def load(p):
    r = [json.loads(l) for l in open(p)]
    return r[0], r[1:]


def check(src, out, name, w, tag):
    a, b = layers(src, w)
    f = np.asarray(a).astype(np.int32) - b
    f[(np.asarray(a) == VOID) | (np.asarray(b) == VOID)] = -10**9
    ok = 0
    q = load(out / f"{name}_{tag}.jsonl")[1]
    seen = {}
    res = []
    for r in q:
        s, u = tuple(r["s"]), tuple(r["u"])
        if r["B"] == BOTTOM:  # joined at no level: no path through defined cells
            lab = ndimage.label(f > -10**9)[0]
            good = not (lab[s] != 0 and lab[s] == lab[u])
        else:
            lab = ndimage.label(f >= r["B"])[0]
            good = lab[s] != 0 and lab[s] == lab[u]
            lab = ndimage.label(f >= r["B"] + 1)[0]
            good = good and not (lab[s] != 0 and lab[s] == lab[u])
        res.append(dict(s=s, u=u, B=r["B"], ok=bool(good), fs=int(f[s]), fu=int(f[u])))
        ok += good
    (out / f"{name}_check.json").write_text(json.dumps(res))
    print(name, "levels agree", ok, "of", len(q))


def med(v):
    return float(np.median(v))


def classes(B, fs, fu):
    B, lo = np.asarray(B), np.minimum(fs, fu)
    return np.where(B >= 1, 0, np.where(lo < 1, 1, 2))  # joined, an endpoint not warm, separated


def summary(src, out, data):
    x = layers(src, "A"); X = layers(src, "D")
    res = {}
    dl = {}
    for w, y in (("A", x), ("D", X)):
        dl[w] = sum(len(numcodecs.Blosc("lz4", 5, 1).encode(np.ascontiguousarray(a))) for a in y)
    for name, w, tag in (("S", "A", "block"), ("L", "D", "path")):
        q = load(out / f"{name}_{tag}.jsonl")[1]
        chk = json.loads((out / f"{name}_check.json").read_text())
        ids = [l.split() for l in open(out / f"{name}_ids.txt")]
        by = np.array([r["bytes"] for r in q], float)
        pv, vf = np.array([r["prove_ms"] for r in q]), np.array([r["verify_ms"] for r in q])
        cl = classes([c["B"] for c in chk], [c["fs"] for c in chk], [c["fu"] for c in chk])
        total = pv + vf + by * 8 / (MBIT * 1e3)
        down = dl[w] * 8 / (MBIT * 1e3)
        cols = dict(bytes=by, down=dl[w] / by)
        d = dict(n=len(q), n_ok=sum(bool(r["ok"]) for r in q), n_agree=sum(c["ok"] for c in chk), offshore=len({i for i, _ in ids}),
                 coastal=len({j for _, j in ids}), ring_share=float(np.mean([r["kind"] == 0 for r in q])), bytes_p50=med(by),
                 bytes_p95=float(np.percentile(by, 95)), bytes_max=float(by.max()), bytes_sum=float(by.sum()), prove_p50=med(pv),
                 prove_p95=float(np.percentile(pv, 95)), prove_max=float(pv.max()), verify_p50=med(vf), verify_p95=float(np.percentile(vf, 95)),
                 verify_max=float(vf.max()), download=dl[w], download_ms=down, faster=int((total < down).sum()), down_over=med(dl[w] / by),
                 classes=[int((cl == k).sum()) for k in range(3)], class_bytes=[med(by[cl == k]) if (cl == k).any() else None for k in range(3)])
        if name == "S":
            tile, path = load(out / "S_tile.jsonl")[1], load(out / "S_path.jsonl")[1]
            kh, krt = load(out / "S_krt.jsonl")
            d["krt_agree"] = sum(a["B"] == b["B"] for a, b in zip(q, krt))
            kb = np.array([r["bytes"] for r in krt], float); tb = np.array([r["bytes"] for r in tile], float)
            pp = np.array([r["prove_ms"] for r in path])
            d.update(krt_p50=med(kb), over_krt=med(by / kb), tile_over=med(tb / by), tile_larger=int((tb > by).sum()), path_prove_p50=med(pp),
                     path_prove_p95=float(np.percentile(pp, 95)), path_same=sum(a["B"] == b["B"] for a, b in zip(q, path)))
            cols.update(over_krt=by / kb, tile_over=tb / by)
            tot = {}
            for (i, _), v in zip(ids, by):
                tot[i] = tot.get(i, 0) + v
            d["one_offshore_bytes"] = [float(min(tot.values())), med(list(tot.values())), float(max(tot.values()))]
            O, C = sorted({i for i, _ in ids}), sorted({j for _, j in ids})
            pos = {(i, j): k for k, (i, j) in enumerate(ids)}
            grid = np.array([[pos[i, j] for j in C] for i in O])
            rng = np.random.default_rng(1)
            take = [grid[np.ix_(rng.integers(len(O), size=len(O)), rng.integers(len(C), size=len(C)))].ravel() for _ in range(10000)]
        else:
            rng = np.random.default_rng(1)
            take = [rng.integers(len(q), size=len(q)) for _ in range(10000)]
        for k, v in cols.items():
            m = [np.median(v[t]) for t in take]
            d[k + "_ci"] = [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]
        res[name] = d
    # the same threshold shares for the random pairs used elsewhere in the paper
    for key, w, f in (("random_A", "A", data / "heatwave_dev200_adhoc.jsonl"), ("random_D", "D", data / "larger_window" / "D_queries.json")):
        q = load(f)[1] if f.suffix == ".jsonl" else json.loads(f.read_text())
        y = x if w == "A" else X
        val = lambda p: int(y[0][tuple(p)]) - int(y[1][tuple(p)])
        cl = classes([r["B"] for r in q], [val(r["s"]) for r in q], [val(r["u"]) for r in q])
        by = np.array([r["bytes"] for r in q], float)
        res[key] = dict(n=len(q), classes=[int((cl == k).sum()) for k in range(3)], class_bytes=[med(by[cl == k]) if (cl == k).any() else None for k in range(3)])
    (out / "station_queries.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def main():
    src, xml, out, step = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4]
    out.mkdir(parents=True, exist_ok=True)
    if step == "stations":
        stations(src, xml, out)
    elif step == "S":
        bench(src, out, "S", "A", "block", "block")
        bench(src, out, "S", "A", "tile", "tile")
        bench(src, out, "S", "A", "block", "path", {"VCL_RING_ROOTS": "path"})
        ordering(src, out)
    elif step == "L":
        bench(src, out, "L", "D", "block", "path", {"VCL_RING_ROOTS": "path"})
    elif step == "check":
        check(src, out, "S", "A", "block")
        check(src, out, "L", "D", "path")
    elif step == "summary":
        summary(src, out, Path(sys.argv[5]))


if __name__ == "__main__":
    main()
