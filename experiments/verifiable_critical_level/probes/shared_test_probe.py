"""Shared-test probe: block certificate vs the strongest tile format, same byte model.

Tile format (cap c = bucket b): summaries allowed only at tile level (one 38-B digest per decided tile), raw
values below; corridors and rings found on tile-capped blocks. Block format: uncapped blocks, raw buckets of b.
Each format takes its best b in 0..5 per query. Both ring-needing and endpoint-decided queries are reported.
Usage: shared_test_probe.py <file> <row0> <col0> <size> <stride> <ring_pairs> <endpoint_pairs> [seed]"""
import sys, time
import numpy as np
from real_probe import load, high_blocks, corridor, ring_nodes, lowrects, VOID
from hierarchical_probe import pyramid, widest
from fair_bytes import fair_bytes

def cert_nodes(mins, maxs, B, cap, s, u, size, need_ring, endpoint):
    hb = high_blocks(mins, B, cap); nodes = [hb[1][k] for k in corridor(hb[0], s, u)]
    if need_ring:
        lb = lowrects(mins, maxs, B, cap); r = ring_nodes(lb[0], lb[1], size, s, u)
        if r is None: return None
        nodes += [lb[2][k] for k in r]
    else:
        nodes.append((0, endpoint[0], endpoint[1]))  # blocked endpoint cell (value == B < B+1)
    return nodes

if __name__ == "__main__":
    path, r0, c0, size, stride, nring, nend = sys.argv[1], *map(int, sys.argv[2:8])
    seed = int(sys.argv[8]) if len(sys.argv) > 8 else 1
    x = load(path, r0, c0, size, stride); valid = x > VOID; top = size.bit_length() - 1
    mins, maxs = pyramid(x); rng = np.random.default_rng(seed)
    print(f"{path} {size}² stride {stride}", flush=True)
    res = {"ring": [], "endpoint": []}; tries = 0; seen = set()
    while (len(res["ring"]) < nring or len(res["endpoint"]) < nend) and tries < 5000:
        tries += 1
        s = tuple(int(v) for v in rng.integers(0, size, 2)); u = tuple(int(v) for v in rng.integers(0, size, 2))
        if not (valid[s] and valid[u]) or abs(s[0]-u[0]) + abs(s[1]-u[1]) < size // 3: continue
        w = widest(x, s, u)
        if w is None: continue
        B = int(w[0]); ep = None
        if x[s] == B: ep = s
        elif x[u] == B: ep = u
        kind = "endpoint" if ep is not None else "ring"
        if len(res[kind]) >= (nend if ep else nring) or (kind == "ring" and B in seen): continue
        if kind == "ring": seen.add(B)
        t = time.time(); tile = {}; ok = True
        for b in range(0, 6):
            n = cert_nodes(mins, maxs, B, b, s, u, size, ep is None, ep)
            if n is None: ok = False; break
            tile[b] = fair_bytes(n, b, top)
        if not ok: continue
        nb = cert_nodes(mins, maxs, B, 30, s, u, size, ep is None, ep)
        if nb is None: continue
        blk = {b: fair_bytes(nb, b, top) for b in range(0, 6)}
        bt, kt = min((v, k) for k, v in tile.items()); bb, kb = min((v, k) for k, v in blk.items())
        res[kind].append((bt, bb))
        print(f"  {kind:8s} B={B} tile {bt} (tile {2**kt}) block {bb} (bucket {2**kb}) ratio {bb/bt:.3f} {time.time()-t:.1f}s", flush=True)
    print(f"  pairs tried {tries}; endpoint-decided share among accepted candidates not tracked")
    for k, v in res.items():
        if v:
            a = np.array(v, float); r = a[:, 1] / a[:, 0]
            print(f"SUMMARY {k}: n={len(a)} tile {np.median(a[:,0]):.0f} block {np.median(a[:,1]):.0f} ratio median {np.median(r):.3f} range {r.min():.3f}-{r.max():.3f}")
