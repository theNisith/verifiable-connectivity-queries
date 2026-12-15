"""Census: how often does the choice of baseline change connectivity between warm cells?

Fields F_t = SST - [(1-t) P_fixed + t P_trailing] on the OISST layers of tools/data/oisst_baselines.py,
active strictly above zero, 4-neighbour components inside the crop. Counts exact numbers of unordered
pairs of distinct cells. "Common" cells are active under both baselines.

    python baseline_census.py <layers dir> <out.json>
"""
import json, sys
from collections import Counter
from pathlib import Path
import numpy as np
from scipy import ndimage

VOID = -32768


def load(d, name):
    return np.fromfile(Path(d) / f"{name}.i16", dtype="<i2").reshape(256, 256).astype(np.int64)


def pairs(counts):
    return int(sum(c * (c - 1) // 2 for c in counts))


def main(d, out):
    sst, p0, p1 = (load(d, n) for n in ("sst_20240315", "p90_fixed", "p90_trailing"))
    valid = sst != VOID
    a0 = valid & (sst - p0 > 0)
    a1 = valid & (sst - p1 > 0)
    l0, _ = ndimage.label(a0)
    l1, _ = ndimage.label(a1)
    common = a0 & a1
    c0 = Counter(l0[a0].tolist()); c1 = Counter(l1[a1].tolist())
    f_common = Counter(l0[common].tolist())
    t_common = Counter(l1[common].tolist())
    both = Counter(zip(l0[common].tolist(), l1[common].tolist()))
    conn_fixed_common = pairs(f_common.values())
    conn_trail_common = pairs(t_common.values())
    conn_both = pairs(both.values())
    # lost pairs whose trailing component of at least one endpoint does not touch the crop edge
    edge = set(np.unique(np.concatenate([l1[0], l1[-1], l1[:, 0], l1[:, -1]])).tolist()) - {0}
    # pairs (x, y), same fixed comp, different trailing comps, at least one trailing comp enclosed
    lost_enclosed = 0
    by_fixed = {}
    for (f, t), v in both.items():
        by_fixed.setdefault(f, []).append((t, v))
    for f, lst in by_fixed.items():
        tot = sum(v for _, v in lst)
        open_ = sum(v for t, v in lst if t in edge)
        # all cross pairs minus cross pairs where both trailing comps touch the edge
        cross = (tot * tot - sum(v * v for _, v in lst)) // 2
        cross_open = (open_ * open_ - sum(v * v for t, v in lst if t in edge)) // 2
        lost_enclosed += cross - cross_open
    res = {
        "valid_cells": int(valid.sum()),
        "median_shift_degC": float(np.median((p1 - p0)[valid]) / 100),
        "shift_p5_degC": float(np.percentile((p1 - p0)[valid], 5) / 100),
        "shift_p95_degC": float(np.percentile((p1 - p0)[valid], 95) / 100),
        "active_fixed": int(a0.sum()), "active_trailing": int(a1.sum()), "active_both": int(common.sum()),
        "connected_pairs_fixed": pairs(c0.values()), "connected_pairs_trailing": pairs(c1.values()),
        "fixed_connected_common": conn_fixed_common,
        "lost": conn_fixed_common - conn_both,
        "gained": conn_trail_common - conn_both,
        "lost_with_enclosed_trailing_component": lost_enclosed,
    }
    res["lost_pct"] = 100 * res["lost"] / conn_fixed_common
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
