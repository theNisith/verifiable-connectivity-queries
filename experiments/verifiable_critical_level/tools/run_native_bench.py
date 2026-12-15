"""Run the native engine on one raster for several bucket sizes and the three formats, and summarise.

  python tools/run_native_bench.py <rows> <cols> <n_pairs> <out.jsonl> <seed> <min_dist|auto> <field> <layer.i16>...
Environment: VCL_BUCKETS, VCL_FORMATS, and VCL_PAIRS (a pairs file to reuse instead of drawing new pairs).
Field spec as in vcl_native ("1" for one layer, "1,-1" for layer0 - layer1, ";c;mask" optional).
Pairs are random cells valid in every used layer at Manhattan distance >= min_dist (auto = min(rows, cols) // 3).
For each query the best bucket size is chosen per format (tile and cell formats get every advantage).
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent
EXE = HERE / "native" / ("vcl_native.exe" if sys.platform == "win32" else "vcl_native")
import os
BUCKETS = tuple(int(v) for v in os.environ.get("VCL_BUCKETS", "2,3,4,5").split(","))
FORMATS = tuple(os.environ.get("VCL_FORMATS", "block,tile,cell").split(","))


def main():
    rows, cols, npairs, out, seed = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
    mind = min(rows, cols) // 3 if sys.argv[6] == "auto" else int(sys.argv[6])
    field, layers = sys.argv[7], sys.argv[8:]
    valid = np.ones((rows, cols), bool)
    for lp in layers:
        valid &= np.fromfile(lp, dtype="<i2").reshape(rows, cols) != -32768
    rng = np.random.default_rng(seed)
    pairs = []
    while len(pairs) < npairs:
        s = (int(rng.integers(rows)), int(rng.integers(cols))); u = (int(rng.integers(rows)), int(rng.integers(cols)))
        if valid[s] and valid[u] and abs(s[0] - u[0]) + abs(s[1] - u[1]) >= mind:
            pairs.append((s, u))
    pf = Path(out).with_suffix(".pairs.txt")
    if os.environ.get("VCL_PAIRS"):  # rerun an earlier query set exactly
        pf.write_text(Path(os.environ["VCL_PAIRS"]).read_text())
    else:
        pf.write_text("".join(f"{s[0]} {s[1]} {u[0]} {u[1]}\n" for s, u in pairs))
    rows_out = []
    with open(out, "w") as fo:
        for b in BUCKETS:
            for fmt in FORMATS:
                r = subprocess.run([str(EXE), "bench", str(rows), str(cols), str(b), fmt, field, str(pf), *layers],
                                   check=True, capture_output=True, text=True)
                for line in r.stdout.splitlines():
                    d = json.loads(line); d["fmt"] = fmt; d["b"] = b
                    fo.write(json.dumps(d) + "\n"); rows_out.append(d)
                print(f"b={b} {fmt} done", file=sys.stderr, flush=True)
    summarise(rows_out)


def summarise(rows_out):
    heads = [d for d in rows_out if d.get("header")]
    q = [d for d in rows_out if not d.get("header")]
    bad = [d for d in q if "error" in d or not d.get("ok")]
    print(f"queries x configs: {len(q)}, failures: {len(bad)}")
    for h in heads:
        if h["cap"] == h["L"]:
            print(f"  b={h['b']}: tree {h['tree_ms']:.0f} ms, hash storage {h['hash_bytes'] / h['raster_bytes']:.1%} of raw raster")
    by = {}
    for d in q:
        if "error" in d:
            continue
        key = (d["s"][0], d["s"][1], d["u"][0], d["u"][1])
        by.setdefault(key, {}).setdefault(d["fmt"], []).append(d)
    ratios = {"tile": {0: [], 1: []}, "cell": {0: [], 1: []}}
    best_bytes = {f: {0: [], 1: []} for f in FORMATS}
    times = []
    for key, f in by.items():
        best = {fmt: min(v, key=lambda d: d["bytes"]) for fmt, v in f.items()}
        kind = best["block"]["kind"]
        k = 0 if kind == 0 else 1
        for fmt in FORMATS:
            if fmt in best:
                best_bytes[fmt][k].append(best[fmt]["bytes"])
        for fmt in ("tile", "cell"):
            if fmt in best:
                ratios[fmt][k].append(best["block"]["bytes"] / best[fmt]["bytes"])
        times.append((best["block"]["prove_ms"], best["block"]["verify_ms"]))
    for k, name in ((0, "ring queries"), (1, "endpoint-decided queries")):
        n = len(best_bytes["block"][k])
        if not n:
            continue
        print(f"{name}: n={n} ({n / len(by):.0%})")
        for fmt in FORMATS:
            print(f"  {fmt:5s} median bytes {np.median(best_bytes[fmt][k]):.0f}")
        for fmt in ("tile", "cell"):
            if not ratios[fmt][k]:
                continue
            r = np.array(ratios[fmt][k])
            print(f"  block/{fmt} ratio median {np.median(r):.3f} (p25 {np.percentile(r, 25):.3f}, p75 {np.percentile(r, 75):.3f}, max {r.max():.3f})")
    t = np.array(times)
    print(f"block prove ms median {np.median(t[:, 0]):.1f}, verify ms median {np.median(t[:, 1]):.2f}")


if __name__ == "__main__":
    main()
