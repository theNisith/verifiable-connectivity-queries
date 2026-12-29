"""Summarize the runs of run.py as in PLAN.md: python analyse.py <out_dir>. Writes <out_dir>/summary.json."""
import json
import sys
from pathlib import Path

import numpy as np

ORDER = [16, 32, 64, 128, 256, 512, 1024, "full"]
METRICS = ("prove_ms", "verify_ms", "bytes")


def load(path):
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    heads = [r for r in rows if r.get("header")]
    queries = {}
    for r in rows:
        if not r.get("header"):
            assert r["ok"] and not r.get("wrong_level_accepted"), (path.name, r)
            queries.setdefault((*r["s"], *r["u"]), []).append(r)
    assert len(queries) == 30, path.name
    for v in queries.values():
        assert len({(r["B"], r["bytes"]) for r in v}) == 1
    return heads, {k: {"B": v[0]["B"], **{m: float(np.median([r[m] for r in v])) for m in METRICS}} for k, v in queries.items()}


def interval(x):
    draws = np.random.default_rng(1).integers(len(x), size=(10_000, len(x)))
    return [float(v) for v in np.percentile(np.median(np.asarray(x)[draws], axis=1), [2.5, 97.5])]


def main():
    out = Path(sys.argv[1])
    summary, levels = {}, {}
    for side in ORDER:
        ours = load(out / f"ours_{side}.jsonl")[1]
        for design in ("ours", "fast", "small", "key", "hash"):
            path = out / f"{design}_{side}.jsonl"
            if not path.exists():
                continue
            heads, q = load(path)
            assert {k: v["B"] for k, v in q.items()} == {k: v["B"] for k, v in ours.items()}, (design, side)
            h = heads[0]
            s = {"cells": h["rows"] * h["cols"]}
            for m in METRICS:
                v = [q[k][m] for k in ours]
                s[m] = {"median": float(np.median(v)), "p95": float(np.percentile(v, 95)), "min": min(v), "max": max(v)}
                if design != "ours":
                    ratio = [q[k][m] / ours[k][m] for k in ours]
                    s[m]["to_ours"] = {"median": float(np.median(ratio)), "ci": interval(ratio), "min": min(ratio),
                                       "max": max(ratio), "ours_better": sum(x > 1 for x in ratio)}
            for k in ("constraints", "compile_ms", "setup_ms", "pk_bytes", "vk_bytes", "owner_peak_mb", "commit_ms",
                      "conjectured_bits", "proven_bits", "hash_bytes"):
                if k in h:
                    s[k] = h[k]
            if design == "ours":
                s["process_peak_mb"] = load(out / f"memory_{side}.jsonl")[0][0]["process_peak_mb"]
                s["commit_ms"] = float(np.median([x["pyramid_ms"] + x["tree_ms"] for x in heads]))
            else:
                with path.open() as f:
                    s["prover_peak_mb"] = max(json.loads(x).get("peak_mb", 0) for x in f)
                s["process_peak_mb"] = max(s["prover_peak_mb"], s["owner_peak_mb"])  # read inside the process
            summary[f"{design}_{side}"] = s
        levels[str(side)] = len(ours)
    full = summary["ours_full"]["cells"]
    for design, a, b in (("key", 256, 512), ("hash", 128, 256)):
        x, y = summary.get(f"{design}_{a}"), summary.get(f"{design}_{b}")
        if x and y:  # slope between the two largest runs, as in the plan
            at = lambda f: f(y) + (f(y) - f(x)) / (y["cells"] - x["cells"]) * (full - y["cells"])
            summary[f"{design}_full_extrapolated"] = {
                "constraints": at(lambda s: s["constraints"]), "prove_s": at(lambda s: s["prove_ms"]["median"]) / 1e3,
                "setup_s": at(lambda s: s["setup_ms"]) / 1e3, "pk_gb": at(lambda s: s["pk_bytes"]) / 1e9,
                "prover_peak_gb": at(lambda s: s["prover_peak_mb"]) / 1e3}
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(f"levels agree on {sum(levels.values())} queries")
    print(f"{'run':12} {'prove ms':>10} {'p95':>9} {'verify':>8} {'bytes':>9} {'peak MB':>8} {'owner ms':>9} | ratio to ours: prove, verify, bytes")
    for k, s in summary.items():
        if "extrapolated" in k:
            print(k, {a: round(b, 1) for a, b in s.items()})
            continue
        owner = s.get("commit_ms", s.get("setup_ms", 0) + s.get("compile_ms", 0))
        r = [s[m].get("to_ours") for m in METRICS]
        tail = "  ".join(f"{x['median']:.3g} [{x['ci'][0]:.3g}, {x['ci'][1]:.3g}]" for x in r) if r[0] else ""
        print(f"{k:12} {s['prove_ms']['median']:10.2f} {s['prove_ms']['p95']:9.1f} {s['verify_ms']['median']:8.3f} "
              f"{s['bytes']['median']:9.0f} {s['process_peak_mb']:8.0f} {owner:9.0f} | {tail}")


if __name__ == "__main__":
    main()
