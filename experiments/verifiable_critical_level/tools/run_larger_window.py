"""Added larger-window test: nested MUR windows A to D (plan in preregistration/larger_window_2015.md).

  python tools/run_larger_window.py <layer dir from mur_window.py> <outdir> [set ...]

Writes <set>_pairs.txt and <set>_cert.jsonl for the sets A, B, C, D (50 pairs each) and D_fixed (the pairs of A placed
in D), or only for the sets named (the pairs file of A must then exist), checks every level with SciPy component labeling, and writes larger_window.json with the summaries.
"""
import json
import subprocess
import sys
import zlib
from pathlib import Path

import numcodecs
import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent.parent
EXE = HERE / "native" / "vcl_native"
VOID = -32768
SHAPE = {"A": (1799, 3600), "B": (3598, 7200), "C": (7196, 14400), "D": (14392, 14400)}
A_IN_D = (1799, 10800)  # row and column of window A's north-west cell inside window D
N, SEED, MBIT = 50, 20151, 50


def draw(valid):
    rows, cols = valid.shape
    rng = np.random.default_rng(SEED)
    pairs = []
    while len(pairs) < N:
        s = (int(rng.integers(rows)), int(rng.integers(cols))); u = (int(rng.integers(rows)), int(rng.integers(cols)))
        if valid[s] and valid[u] and abs(s[0] - u[0]) + abs(s[1] - u[1]) >= min(rows, cols) // 3:
            pairs.append(s + u)
    return pairs


def bench(rows, cols, pf, layers, out):
    """Run the engine in a child of its own so that ru_maxrss is this run's peak."""
    code = ("import resource,subprocess,sys\n"
            "r=subprocess.run(sys.argv[2:],stdout=open(sys.argv[1],'w'))\n"
            "print(r.returncode,resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)")
    cmd = [str(EXE), "bench", str(rows), str(cols), "3", "block", "1,-1", str(pf), *map(str, layers)]
    r = subprocess.run([sys.executable, "-c", code, str(out), *cmd], capture_output=True, text=True, check=True)
    rc, kb = map(int, r.stdout.split())
    return rc, kb * 1024


def boot(v):
    rng = np.random.default_rng(1)
    m = np.median(np.asarray(v)[rng.integers(len(v), size=(10000, len(v)))], axis=1)
    return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    names = sys.argv[3:] or ["A", "B", "C", "D", "D_fixed"]
    done = out / "larger_window.json"
    res = json.loads(done.read_text()) if sys.argv[3:] and done.exists() else {}
    for name in names:
        w = name[0]
        rows, cols = SHAPE[w]
        paths = [src / f"{w}_sst.i16", src / f"{w}_p90.i16"]
        x = [np.fromfile(p, "<i2").reshape(rows, cols) for p in paths]
        valid = (x[0] != VOID) & (x[1] != VOID)
        if name == "D_fixed":
            dr, dc = A_IN_D
            pairs_a = [tuple(map(int, l.split())) for l in open(out / "A_pairs.txt")]
            pairs = [(a + dr, b + dc, c + dr, d + dc) for a, b, c, d in pairs_a]
        else:
            pairs = draw(valid)
        pf = out / f"{name}_pairs.txt"
        pf.write_text("".join("%d %d %d %d\n" % p for p in pairs))
        dl = {}
        for key, c in (("lz4", numcodecs.Blosc("lz4", 5, 1)), ("zstd9_bitshuffle", numcodecs.Blosc("zstd", 9, 2))):
            dl[key] = sum(len(c.encode(a)) for a in x)
        bbox = []
        for a, b, c, d in pairs:
            r0, r1, c0, c1 = min(a, c), max(a, c), min(b, d), max(b, d)
            bbox.append(sum(len(zlib.compress(np.ascontiguousarray(y[r0:r1 + 1, c0:c1 + 1]).tobytes(), 6)) for y in x))
        del x
        rc, peak = bench(rows, cols, pf, paths, out / f"{name}_cert.jsonl")
        lines = [json.loads(l) for l in open(out / f"{name}_cert.jsonl")]
        head, q = lines[0], lines[1:]
        print(name, "engine exit", rc, "queries", len(q), flush=True)
        # independent levels: s and u joined at t = B, not joined at t = B + 1 (all values are integers)
        f = np.where(valid, np.fromfile(paths[0], "<i2").reshape(rows, cols).astype(np.int32)
                     - np.fromfile(paths[1], "<i2").reshape(rows, cols), -10**9).astype(np.int32)
        agree = 0
        for r in q:
            if "error" in r:
                continue
            s, u, ok = tuple(r["s"]), tuple(r["u"]), True
            if r["B"] > -2**31:
                lab, _ = ndimage.label(f >= r["B"])
                ok = lab[s] != 0 and lab[s] == lab[u]
            lab, _ = ndimage.label(f >= max(r["B"] + 1, -10**8))
            ok = ok and not (lab[s] != 0 and lab[s] == lab[u])
            r["level_agrees"] = bool(ok)
            agree += ok
        good = [r for r in q if "error" not in r]
        by = np.array([r["bytes"] for r in good], float)
        best = min(dl.values())
        col = lambda k: np.array([r[k] for r in good], float)
        res[name] = dict(
            rows=rows, cols=cols, cells=rows * cols, valid_share=float(valid.mean()), engine_exit=rc, n=len(pairs), n_done=len(good),
            n_verified=sum(r["ok"] for r in good), n_level_agrees=int(agree), ring_share=float(np.mean(col("kind") == 0)),
            root=head["root"], owner_ms=head["pyramid_ms"] + head["tree_ms"], hash_bytes=head["hash_bytes"], raster_bytes=head["raster_bytes"],
            peak_bytes=peak, bytes_p50=float(np.median(by)), bytes_p50_ci=boot(by), bytes_p95=float(np.percentile(by, 95)), bytes_max=float(by.max()),
            prove_ms_p50=float(np.median(col("prove_ms"))), prove_ms_p95=float(np.percentile(col("prove_ms"), 95)), prove_ms_max=float(col("prove_ms").max()),
            verify_ms_p50=float(np.median(col("verify_ms"))), verify_ms_p95=float(np.percentile(col("verify_ms"), 95)), verify_ms_max=float(col("verify_ms").max()),
            download=dl, download_s_50mbit={k: v * 8 / (MBIT * 1e6) for k, v in dl.items()}, cert_ms_50mbit=float(np.median(by)) * 8 / (MBIT * 1e3),
            lz4_over_cert=float(np.median(dl["lz4"] / by)), lz4_over_cert_ci=boot(dl["lz4"] / by), best_over_cert=float(np.median(best / by)),
            bbox_over_cert=float(np.median([z / r["bytes"] for z, r in zip(bbox, q) if "error" not in r])))
        (out / f"{name}_queries.json").write_text(json.dumps([dict(r, bbox_zlib=z) for r, z in zip(q, bbox)]))
        (out / "larger_window.json").write_text(json.dumps(res, indent=1))
        print(json.dumps(res[name]), flush=True)


if __name__ == "__main__":
    main()
