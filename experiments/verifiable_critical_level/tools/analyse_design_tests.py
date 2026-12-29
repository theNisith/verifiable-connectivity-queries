"""Summaries of parts D to F of preregistration/design_tests_2026.md.

  python tools/analyse_design_tests.py <dir with the raw outputs> <paper data dir> <out.json>
Raw outputs: trees_*.jsonl (native/per_layer_trees), ordering_q<q>.jsonl (native/krt_baseline), ours_b<b>.jsonl (vcl_native).
"""
import json
import sys
from pathlib import Path

import numpy as np

raw, data, out = map(Path, sys.argv[1:4])


def load(p):
    head, *q = [json.loads(l) for l in open(p)]
    return head, q


def ci(x, seed=1, n=10000):
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    m = np.median(x[rng.integers(len(x), size=(n, len(x)))], axis=1)
    return [float(np.median(x)), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


res = {"trees": {}}
for p in sorted(raw.glob("trees_*.jsonl")):
    h, q = load(p)
    r = [a["split"] / a["joint"] for a in q]
    res["trees"][p.stem[6:]] = dict(
        committed=h["m"], used=h["used"], n=len(q), all_ok=all(a["joint_ok"] and a["split_ok"] for a in q),
        joint_median=float(np.median([a["joint"] for a in q])), split_median=float(np.median([a["split"] for a in q])),
        split_over_joint=ci(r), split_over_joint_range=[min(r), max(r)], split_smaller=sum(x < 1 for x in r),
        joint_verify_ms_p50=float(np.median([a["joint_verify_ms"] for a in q])), split_verify_ms_p50=float(np.median([a["split_verify_ms"] for a in q])),
        joint_verify_ms_p95=float(np.percentile([a["joint_verify_ms"] for a in q], 95)),
        split_verify_ms_p95=float(np.percentile([a["split_verify_ms"] for a in q], 95)),
        joint_storage=h["joint_hash_bytes"] / h["raster_bytes"], split_storage=h["split_hash_bytes"] / h["raster_bytes"],
        joint_owner_ms=h["joint_owner_ms"], split_owner_ms=h["split_owner_ms"],
        flips=[sum(a["flips"][k] for a in q) for k in range(3)], compressions_median=float(np.median([a["compressions"] for a in q])))

# two and four committed layers on the same 60 pairs, one joint tree
a, b = load(raw / "trees_two_layers_same_pairs.jsonl")[1], load(raw / "trees_c4_sst_minus_p90.jsonl")[1]
assert [(x["s"], x["u"], x["B"]) for x in a] == [(x["s"], x["u"], x["B"]) for x in b]
stored = json.load(open(data / "multilayer_c4.json"))["fields"]["sst_minus_p90"]["queries"]
assert [x["joint"] for x in b] == [x["adhoc"] for x in stored]  # the published certificate sizes
exact = [x["exact"] for x in stored]
res["layer_count"] = dict(n=len(a), four_over_two=ci([y["joint"] / x["joint"] for x, y in zip(a, b)]),
                          two_over_exact=ci([x["joint"] / e for x, e in zip(a, exact)]), four_over_exact=ci([x["joint"] / e for x, e in zip(b, exact)]),
                          split_two_over_four=float(np.median([y["split"] / x["split"] for x, y in zip(a, b)])))

ours = {}
for b_ in (3, 4, 5, 6):
    h, q = load(raw / f"ours_b{b_}.jsonl")
    assert all(x["ok"] for x in q)
    ours[b_] = [x["bytes"] for x in q]
    res.setdefault("ours", {})[str(b_)] = dict(storage_over_rasters=h["hash_bytes"] / h["raster_bytes"], storage=h["hash_bytes"], median=float(np.median(ours[b_])),
                                                p95=float(np.percentile(ours[b_], 95)))
for k in range(4, 11):
    h, q = load(raw / f"ordering_q{k}.jsonl")
    p = [x["bytes"] for x in q]
    extra = np.mean(ours[3]) - np.mean(p)
    res.setdefault("ordering", {})[str(k)] = dict(storage=h["storage_bytes"], storage_over_field=h["storage_bytes"] / h["raster_bytes"], median=float(np.median(p)), p95=float(np.percentile(p, 95)),
                                                   ours_over=ci([x / y for x, y in zip(ours[3], p)]), ours_smaller=sum(x < y for x, y in zip(ours[3], p)),
                                                   break_even=float(h["storage_bytes"] / extra) if extra > 0 else None)

# part F: the hash part of the verifier inside gnark's SHA-256 circuit
z = {r["circuit"]: r for r in json.load(open(data / "zk_microbench.json"))["runs"]}
x1, x64 = z["sha256_x1"], z["sha256_x64"]
per_c = (x64["constraints"] - x1["constraints"]) / 63
c = [x["compressions"] for x in load(raw / "trees_dev200.jsonl")[1]]
res["proving_the_check"] = dict(compressions=[float(np.median(c)), float(np.percentile(c, 95)), min(c), max(c)], constraints_per_compression=per_c,
                                seconds_per_compression=x64["prove_s"] / 64, median_constraints=float(np.median(c)) * per_c, median_prove_s=float(np.median(c)) * x64["prove_s"] / 64)
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
