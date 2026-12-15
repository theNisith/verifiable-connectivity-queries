"""Query-time fields over three and four committed layers, with masks, and a near-cancelling difference.

  python tools/run_multilayer.py <rows> <cols> <out.json> <n_pairs> <seed> <name=spec> ... -- <layer.i16> ...

For every field spec (weights;offset;mask, see native/README.md) over the SAME committed layers, this
draws query pairs that are defined in that field (every used layer non-void and the mask positive), then runs
  - the query-time certificate over the committed layers (bucket level 3, block format),
  - the exact-field certificate: the field itself committed as one layer (the owner precomputed it),
  - the owner-precomputed merge-tree ordering for that field (krt_baseline, q = 4),
and writes per-query records plus a summary per field. The exact field must fit in int16 (checked).
"""
import json, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent.parent
EXE = HERE / "native" / ("vcl_native.exe" if sys.platform == "win32" else "vcl_native")
KRT = HERE / "native" / ("krt_baseline.exe" if sys.platform == "win32" else "krt_baseline")
VOID = -32768


def parse(spec, m):
    parts = spec.split(";")
    w = [int(x) for x in parts[0].split(",")]
    c = int(parts[1]) if len(parts) > 1 else 0
    mask = int(parts[2]) if len(parts) > 2 else -1
    assert len(w) == m
    return w, c, mask


def derived(layers, w, c, mask):
    valid = np.ones(layers[0].shape, bool)
    f = np.full(layers[0].shape, c, np.int64)
    for k, x in enumerate(layers):
        if k == mask:
            valid &= (x != VOID) & (x > 0)
        elif w[k]:
            valid &= x != VOID
            f += w[k] * x.astype(np.int64)
    return f, valid


def run(cmd):
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()
    return [json.loads(l) for l in out]


def main():
    i = sys.argv.index("--")
    rows, cols, out, npairs, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
    specs = [a.split("=", 1) for a in sys.argv[6:i]]
    paths = sys.argv[i + 1:]
    layers = [np.fromfile(p, "<i2").reshape(rows, cols) for p in paths]
    res = {"layers": paths, "fields": {}}
    with tempfile.TemporaryDirectory() as tmp:
        for name, spec in specs:
            w, c, mask = parse(spec, len(layers))
            f, valid = derived(layers, w, c, mask)
            fv = f[valid]
            assert fv.min() > VOID and fv.max() <= 32767, f"{name}: exact field does not fit in int16"
            ex = np.where(valid, f, VOID).astype("<i2")
            exp = Path(tmp) / f"{name}.i16"; ex.tofile(exp)
            rng = np.random.default_rng(seed)
            idx = np.argwhere(valid)
            mind = min(rows, cols) // 3
            pairs = []
            while len(pairs) < npairs:
                s, u = idx[rng.integers(len(idx))], idx[rng.integers(len(idx))]
                if abs(int(s[0]) - int(u[0])) + abs(int(s[1]) - int(u[1])) >= mind:
                    pairs.append((s, u))
            pf = Path(tmp) / f"{name}.pairs.txt"
            pf.write_text("".join(f"{s[0]} {s[1]} {u[0]} {u[1]}\n" for s, u in pairs))
            ad = run([str(EXE), "bench", str(rows), str(cols), "3", "block", spec, str(pf), *paths])
            xe = run([str(EXE), "bench", str(rows), str(cols), "3", "block", "1", str(pf), str(exp)])
            kr = run([str(KRT), str(rows), str(cols), "4", str(pf), str(exp)])
            q = []
            for a, e, k in zip(ad[1:], xe[1:], kr[1:]):
                assert a["s"] == e["s"] == k["s"] and a["u"] == e["u"] == k["u"]
                q.append(dict(s=a["s"], u=a["u"], kind=a["kind"], B=a["B"], ok=bool(a["ok"] and e["ok"]),
                              agree=a["B"] == e["B"] == k["B"], adhoc=a["bytes"], exact=e["bytes"], krt=k["bytes"],
                              prove=a["prove_ms"], verify=a["verify_ms"]))
            med = lambda key: float(np.median([r[key] for r in q]))
            ratio = lambda a_, b_: float(np.median([r[a_] / r[b_] for r in q]))
            summ = dict(spec=spec, used_layers=sum(1 for k in range(len(layers)) if w[k] or k == mask),
                        valid_share=float(valid.mean()), n=len(q), all_ok=all(r["ok"] for r in q),
                        n_agree=sum(r["agree"] for r in q), ring_share=float(np.mean([r["kind"] == 0 for r in q])),
                        adhoc_median=med("adhoc"), exact_median=med("exact"), krt_median=med("krt"),
                        adhoc_over_exact=ratio("adhoc", "exact"), adhoc_over_krt=ratio("adhoc", "krt"),
                        prove_p50=med("prove"), prove_p95=float(np.percentile([r["prove"] for r in q], 95)),
                        verify_p95=float(np.percentile([r["verify"] for r in q], 95)),
                        owner_storage_frac=ad[0]["hash_bytes"] / ad[0]["raster_bytes"], owner_ms=ad[0]["tree_ms"] + ad[0]["pyramid_ms"])
            res["fields"][name] = dict(summary=summ, queries=q)
            print(name, json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in summ.items()}), flush=True)
    Path(out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
