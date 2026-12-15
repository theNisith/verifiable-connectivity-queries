"""Resolution scaling: the same area and the same geographic query pairs at several strides.

  python tools/run_scaling.py <source.hgt.gz> <out_dir> <n_pairs> <seed> [strides...]
For each stride, writes the subsampled raster, runs the block certificate (best bucket size) and the
owner-precomputed ordering baseline (krt_baseline) on the same pairs, and prints a summary table.
Tile-format certificates are also run (best bucket size) at every stride.
"""
import json, subprocess, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
from to_i16 import load

EXE = HERE / "native" / ("vcl_native.exe" if sys.platform == "win32" else "vcl_native")
KRT = HERE / "native" / ("krt_baseline.exe" if sys.platform == "win32" else "krt_baseline")


def run(cmd):
    return [json.loads(l) for l in subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()]


def main():
    src, out, npairs, seed = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    strides = [int(s) for s in sys.argv[5:]] or [8, 4, 2, 1]
    out.mkdir(parents=True, exist_ok=True)
    full = load(src)
    side = full.shape[0] - 1  # HGT tiles overlap by one row/column
    rng = np.random.default_rng(seed)
    S = max(strides)
    pairs = []  # in full-resolution coordinates, on the coarsest lattice so every stride sees the same points
    while len(pairs) < npairs:
        s = tuple(int(v) * S for v in rng.integers(0, side // S, 2)); u = tuple(int(v) * S for v in rng.integers(0, side // S, 2))
        if abs(s[0] - u[0]) + abs(s[1] - u[1]) >= side // 3:
            pairs.append((s, u))
    summary = []
    for st in strides:
        x = full[:side:st, :side:st]
        n = x.shape[0]
        rp = out / f"s{st}.i16"; x.astype("<i2").tofile(rp)
        pf = out / f"s{st}.pairs.txt"
        pf.write_text("".join(f"{s[0] // st} {s[1] // st} {u[0] // st} {u[1] // st}\n" for s, u in pairs))
        res = {}
        heads = {}
        fmts = ("block", "tile")
        for b in (3, 4, 5):
            for fmt in fmts:
                lines = run([str(EXE), "bench", str(n), str(n), str(b), fmt, "1", str(pf), str(rp)])
                heads[(b, fmt)] = lines[0]
                for d in lines[1:]:
                    d["b"] = b
                    res.setdefault((fmt, tuple(d["s"] + d["u"])), []).append(d)
        krt = run([str(KRT), str(n), str(n), "4", str(pf), str(rp)])
        kb = {tuple(d["s"] + d["u"]): d for d in krt[1:]}
        rows = []
        for (fmt, key), v in res.items():
            if fmt != "block":
                continue
            best = min(v, key=lambda d: d["bytes"])
            assert all(d["ok"] for d in v), v
            assert kb[key]["B"] == best["B"], (key, kb[key]["B"], best["B"])
            tile = min(res[("tile", key)], key=lambda d: d["bytes"])["bytes"] if ("tile", key) in res else None
            per_b = {f"block_b{d['b']}": dict(bytes=d["bytes"], kind=d["kind"], prove=d["prove_ms"], verify=d["verify_ms"]) for d in v}
            per_b.update({f"tile_b{d['b']}": dict(bytes=d["bytes"], prove=d["prove_ms"]) for d in res.get(("tile", key), [])})
            rows.append(dict(kind=best["kind"], block=best["bytes"], tile=tile, krt=kb[key]["bytes"],
                             prove=best["prove_ms"], verify=best["verify_ms"], s=list(key[:2]), u=list(key[2:]), **per_b))
        with open(out / f"s{st}.json", "w") as fo:
            json.dump(dict(stride=st, n=n, heads={f"{k[0]}_{k[1]}": h for k, h in heads.items()}, krt_head=krt[0], rows=rows), fo)
        blk = np.array([r["block"] for r in rows]); kr = np.array([r["krt"] for r in rows])
        tl = [r["tile"] / r["block"] for r in rows if r["tile"]]
        ring = [r for r in rows if r["kind"] == 0]
        line = (f"stride {st} n={n}: block median {np.median(blk):.0f} B (p95 {np.percentile(blk, 95):.0f}), ring share {len(ring)}/{len(rows)}, "
                f"krt median {np.median(kr):.0f} B, block/krt {np.median(blk / kr):.2f}, tile/block {np.median(tl) if tl else float('nan'):.2f}, "
                f"prove p50 {np.median([r['prove'] for r in rows]):.0f} ms p95 {np.percentile([r['prove'] for r in rows], 95):.0f} ms, "
                f"verify p50 {np.median([r['verify'] for r in rows]):.2f} ms, krt build {krt[0]['tree_ms'] + krt[0]['hash_ms']:.0f} ms "
                f"storage {krt[0]['storage_bytes'] / krt[0]['raster_bytes']:.1f}x, block tree b=4 {heads[(4, 'block')]['tree_ms']:.0f} ms "
                f"storage {heads[(4, 'block')]['hash_bytes'] / heads[(4, 'block')]['raster_bytes']:.1%}")
        print(line, flush=True)
        summary.append(line)


if __name__ == "__main__":
    main()
