"""Real-data probe: block vs cell certificates (corridor + ring) with a Merkle-quadtree byte model.

Usage: real_probe.py <terrain-hgt.gz|oisst.nc> <row0> <col0> <size> <stride> <pairs> [seed]
Masked/void cells are set to -32768 (never active, always usable in a ring).
"""
import gzip, sys, time
from collections import deque
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import shortest_path
from hierarchical_probe import pyramid, widest
from fair_bytes import best
from ring_probe import low_blocks, seg_cross, center, D1, D2

VOID = -32768

def load(path, r0, c0, size, stride):
    if path.endswith(".hgt.gz"):
        raw = np.frombuffer(gzip.open(path).read(), dtype=">i2").reshape(3601, 3601).astype(np.int32)
    else:
        import netCDF4
        ds = netCDF4.Dataset(path); v = ds.variables["sst"]; v.set_auto_maskandscale(False)
        raw = np.asarray(v[0, 0]).astype(np.int32); fill = int(v._FillValue); raw[raw == fill] = VOID
        raw = raw[::-1]  # north up
    x = raw[r0:r0 + size * stride:stride, c0:c0 + size * stride:stride].copy()
    assert x.shape == (size, size), x.shape
    x[x <= -32767] = VOID
    return x

def high_blocks(mins, B, max_level):
    n = mins[0].shape[0]; ids = -np.ones((n, n), np.int64); rects = []
    L = min(len(mins) - 1, max_level); anc = np.zeros((n >> L, n >> L), bool)
    for l in range(L, -1, -1):
        if l < L: anc = np.repeat(np.repeat(anc, 2, 0), 2, 1)
        ok = mins[l] >= B; new = ok & ~anc; s = 1 << l
        for i, j in zip(*np.nonzero(new)):
            ids[i*s:(i+1)*s, j*s:(j+1)*s] = len(rects); rects.append((l, i, j))
        anc |= ok
    return ids, rects

def corridor(ids, s, u):
    n = ids.shape[0]; adj = {}
    for a, b in ((ids[:, :-1], ids[:, 1:]), (ids[:-1, :], ids[1:, :])):
        m = (a >= 0) & (b >= 0) & (a != b)
        pairs = np.unique(np.stack([a[m], b[m]], 1), axis=0)
        for p, q in pairs.tolist():
            adj.setdefault(p, []).append(q); adj.setdefault(q, []).append(p)
    src, dst = int(ids[s]), int(ids[u]); prev = {src: None}; dq = deque([src])
    while dq:
        v = dq.popleft()
        if v == dst: break
        for w in adj.get(v, ()):
            if w not in prev: prev[w] = v; dq.append(w)
    out = []; v = dst
    while v is not None: out.append(v); v = prev[v]
    return out

def ring_nodes(ids, rects_rc, n, s, u):
    """Minimum odd ring; returns list of block indices (exterior omitted) or None. rects_rc in cell coords."""
    gamma = ((s[0] + .5 + D1, s[1] + .5 + D2, u[1] + .5 + D2), (u[1] + .5 + D2, s[0] + .5 + D1, u[0] + .5 + D1))
    P, Q, PT = [], [], []
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        a = ids[0:n - dr, max(0, -dc):n - max(0, dc)]; b = ids[dr:n, max(0, dc):n - max(0, -dc)]
        m = (a >= 0) & (b >= 0) & (a != b)
        r, c = np.nonzero(m); ca = c + max(0, -dc)
        if dr == 0: pt = np.stack([r + .5, ca + 1.0], 1)
        elif dc == 0: pt = np.stack([r + 1.0, ca + .5], 1)
        elif dc == 1: pt = np.stack([r + 1.0, ca + 1.0], 1)
        else: pt = np.stack([r + 1.0, ca + 0.0], 1)
        P.append(a[m]); Q.append(b[m]); PT.append(pt)
    P = np.concatenate(P); Q = np.concatenate(Q); PT = np.concatenate(PT)
    lo, hi = np.minimum(P, Q), np.maximum(P, Q)
    _, first = np.unique(lo * (len(rects_rc) + 1) + hi, return_index=True)
    N = len(rects_rc); E = N; edges = []
    cen = np.array([center(r) for r in rects_rc])
    for k in first.tolist():
        p, q, pt = int(lo[k]), int(hi[k]), tuple(PT[k])
        par = (seg_cross(tuple(cen[p]), pt, gamma) + seg_cross(pt, tuple(cen[q]), gamma)) & 1
        edges.append((p, q, par))
    for k, (r0, r1, c0, c1) in enumerate(rects_rc):
        for side, pt in ((r0 == 0, (0.0, (c0 + c1) / 2)), (r1 == n, (float(n), (c0 + c1) / 2)),
                         (c0 == 0, ((r0 + r1) / 2, 0.0)), (c1 == n, ((r0 + r1) / 2, float(n)))):
            if side: edges.append((k, E, seg_cross(tuple(cen[k]), pt, gamma) & 1)); break
    M = N + 1; rows, cols = [], []
    for p, q, par in edges:
        for sd in (0, 1):
            rows += [p + sd * M, q + sd * M]; cols += [q + (sd ^ par) * M, p + (sd ^ par) * M]
    G = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(2 * M, 2 * M))
    odd = [(p, q) for p, q, par in edges if par]
    if not odd: return None
    srcs = sorted({q for _, q in odd}); idx = {v: k for k, v in enumerate(srcs)}
    dist, pred = shortest_path(G, method="D", unweighted=True, directed=False, indices=srcs, return_predecessors=True)
    best, arg = np.inf, None
    for p, q in odd:
        d = dist[idx[q], p]
        if d + 1 < best: best, arg = d + 1, (p, q)
    if arg is None or not np.isfinite(best): return None
    p, q = arg; row = idx[q]; v = p; nodes = [p]
    while v != q:
        v = pred[row, v]; nodes.append(v % M)
    return [w for w in set(nodes) if w != E]

def merkle_bytes(nodes):
    """Bytes to authenticate a set of quadtree nodes (level, i, j): 6 B per node (min, max, chain code)
    + 32 B per sibling hash that cannot be derived from the set (shared auth paths counted once)."""
    top = TOTAL.bit_length() - 1
    nodes = set(nodes); known = set()
    for l, i, j in nodes:
        while l <= top:
            known.add((l, i, j)); l, i, j = l + 1, i // 2, j // 2
    need = set()
    for l, i, j in nodes:
        while l < top:
            pi, pj = i // 2, j // 2
            for di in (0, 1):
                for dj in (0, 1):
                    sib = (l, 2 * pi + di, 2 * pj + dj)
                    if sib not in known: need.add(sib)
            l, i, j = l + 1, pi, pj
    return 6 * len(nodes) + 32 * len(need)

def to_rc(rect_lij):
    l, i, j = rect_lij; s = 1 << l; return (i * s, (i + 1) * s, j * s, (j + 1) * s)

def lowrects(mins, maxs, B, max_level):
    ids, rects = low_blocks(mins, maxs, B, max_level)
    lij = []
    for r0, r1, c0, c1 in rects:
        s = int(r1 - r0); l = s.bit_length() - 1; lij.append((l, r0 // s, c0 // s))
    return ids, rects, lij

if __name__ == "__main__":
    path, r0, c0, size, stride, pairs = sys.argv[1], *map(int, sys.argv[2:7])
    seed = int(sys.argv[7]) if len(sys.argv) > 7 else 1
    x = load(path, r0, c0, size, stride); TOTAL = size
    valid = x > VOID
    print(f"{path} crop {size}² stride {stride}: valid {valid.mean():.2%}, range {x[valid].min()}..{x[valid].max()}")
    mins, maxs = pyramid(x); rng = np.random.default_rng(seed); rows = []; tries = 0; saddles = set()
    while len(rows) < pairs and tries < 2000:
        tries += 1
        s = tuple(int(v) for v in rng.integers(0, size, 2)); u = tuple(int(v) for v in rng.integers(0, size, 2))
        if not (valid[s] and valid[u]) or abs(s[0]-u[0]) + abs(s[1]-u[1]) < size // 3: continue
        res = widest(x, s, u)
        if res is None: continue
        B = res[0]
        if B <= VOID or min(x[s], x[u]) == B or B in saddles: continue
        saddles.add(B); t = time.time()
        hb = high_blocks(mins, B, 30); hc = high_blocks(mins, B, 0)
        cb, cc = corridor(hb[0], s, u), corridor(hc[0], s, u)
        lb = lowrects(mins, maxs, B, 30); lc = lowrects(mins, maxs, B, 0)
        rb, rc = ring_nodes(lb[0], lb[1], size, s, u), ring_nodes(lc[0], lc[1], size, s, u)
        if rb is None or rc is None: continue
        block_nodes = [hb[1][k] for k in cb] + [lb[2][k] for k in rb]
        cell_nodes = [hc[1][k] for k in cc] + [lc[2][k] for k in rc]
        bb, cb_ = merkle_bytes(block_nodes), merkle_bytes(cell_nodes)
        top = size.bit_length() - 1
        (fc, kc), (fb, kb) = best(cell_nodes, top), best(block_nodes, top)
        fb0 = min(fb, best(block_nodes, top, 0)[0])
        rows.append((len(cc), len(cb), len(rc), len(rb), cb_, bb, fc, fb))
        print(f"  B={B} path {len(cc)}→{len(cb)} blocks, ring {len(rc)}→{len(rb)}, old {cb_}→{bb} ({bb/cb_:.3f}) | fair cell {fc}(k={2**kc}) block {fb}(k={2**kb}) ratio {fb/fc:.3f} {time.time()-t:.1f}s", flush=True)
    a = np.array(rows, float)
    if len(a):
        print(f"SUMMARY pairs={len(a)} path {np.median(a[:,0]):.0f}→{np.median(a[:,1]):.0f}  ring {np.median(a[:,2]):.0f}→{np.median(a[:,3]):.0f}  "
              f"bytes {np.median(a[:,4]):.0f}→{np.median(a[:,5]):.0f}  median byte ratio {np.median(a[:,5]/a[:,4]):.3f} | FAIR {np.median(a[:,6]):.0f}→{np.median(a[:,7]):.0f} ratio median {np.median(a[:,7]/a[:,6]):.3f} range {np.min(a[:,7]/a[:,6]):.3f}-{np.max(a[:,7]/a[:,6]):.3f}")
