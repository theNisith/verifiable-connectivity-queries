"""Probe for gate G-ring: minimum odd-crossing ring of low quadtree blocks vs cell-level minimum."""
import sys
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import shortest_path
from hierarchical_probe import field, pyramid, widest

D1, D2 = 0.0131, 0.0173  # perturbation of the reference walk

def low_blocks(mins, maxs, B, max_level):
    n = mins[0].shape[0]; ids = -np.ones((n, n), np.int64); rects = []
    L = min(len(maxs) - 1, max_level)
    anc = np.zeros((n >> L, n >> L), bool)
    for l in range(L, -1, -1):
        if l < L: anc = np.repeat(np.repeat(anc, 2, 0), 2, 1)
        ok = maxs[l] <= B
        new = ok & ~anc
        s = 1 << l
        for i, j in zip(*np.nonzero(new)):
            ids[i*s:(i+1)*s, j*s:(j+1)*s] = len(rects); rects.append((i*s, (i+1)*s, j*s, (j+1)*s))
        anc |= ok
    return ids, rects

def seg_cross(p, q, gamma):
    """Number of proper intersections of segment pq with the two axis-aligned segments of gamma."""
    (y0, x0), (y1, x1) = p, q; count = 0
    (hy, hx0, hx1), (vx, vy0, vy1) = gamma
    if (y0 - hy) * (y1 - hy) < 0:
        x = x0 + (hy - y0) * (x1 - x0) / (y1 - y0)
        if min(hx0, hx1) < x < max(hx0, hx1): count += 1
    if (x0 - vx) * (x1 - vx) < 0:
        y = y0 + (vx - x0) * (y1 - y0) / (x1 - x0)
        if min(vy0, vy1) < y < max(vy0, vy1): count += 1
    return count

def center(rect):
    r0, r1, c0, c1 = rect; return ((r0 + r1) / 2, (c0 + c1) / 2)

def min_ring(ids, rects, s, u, n):
    gamma = ((s[0] + .5 + D1, s[1] + .5 + D2, u[1] + .5 + D2), (u[1] + .5 + D2, s[0] + .5 + D1, u[0] + .5 + D1))
    contacts = {}
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        a = ids[0:n - dr, max(0, -dc):n - max(0, dc)]
        b = ids[dr:n, max(0, dc):n - max(0, -dc)]
        m = (a >= 0) & (b >= 0) & (a != b)
        for r, c in zip(*np.nonzero(m)):
            ra, ca = int(r), int(c) + max(0, -dc)
            p, q = int(a[r, c]), int(b[r, c])
            key = (min(p, q), max(p, q))
            if dr == 0: pt, kind = (ra + .5, ca + 1.0), 0
            elif dc == 0: pt, kind = (ra + 1.0, ca + .5), 0
            elif dc == 1: pt, kind = (ra + 1.0, ca + 1.0), 1
            else: pt, kind = (ra + 1.0, float(ca)), 1
            if key not in contacts or kind < contacts[key][1]:
                contacts[key] = (pt, kind)
    N = len(rects); E = N  # exterior node
    edges = []
    for (p, q), (pt, _) in contacts.items():
        par = (seg_cross(center(rects[p]), pt, gamma) + seg_cross(pt, center(rects[q]), gamma)) & 1
        edges.append((p, q, par))
    for k, (r0, r1, c0, c1) in enumerate(rects):
        for side, pt in ((r0 == 0, (0.0, (c0 + c1) / 2)), (r1 == n, (float(n), (c0 + c1) / 2)),
                         (c0 == 0, ((r0 + r1) / 2, 0.0)), (c1 == n, ((r0 + r1) / 2, float(n)))):
            if side:
                edges.append((k, E, seg_cross(center(rects[k]), pt, gamma) & 1)); break
    M = N + 1
    rows, cols = [], []
    for p, q, par in edges:
        for side in (0, 1):
            rows += [p + side * M, q + side * M]; cols += [q + (side ^ par) * M, p + (side ^ par) * M]
    G = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(2 * M, 2 * M))
    odd = [(p, q) for p, q, par in edges if par]
    global DEBUG
    DEBUG = dict(N=N, edges=len(edges), odd=len(odd), ext=sum(1 for e in edges if e[1]==E))
    if not odd: return None
    srcs = sorted({q for _, q in odd})
    dist = shortest_path(G, method="D", unweighted=True, directed=False, indices=srcs)
    index = {v: k for k, v in enumerate(srcs)}
    best = min(1 + dist[index[q], p] for p, q in odd)  # path q->p with even parity closes an odd cycle
    if not np.isfinite(best): return None
    return int(best) - (1 if True else 0)  # blocks visited ~ edges in cycle (exterior counted once, free)

if __name__ == '__main__':
    n = int(sys.argv[1]); trials = int(sys.argv[2])
    rng = np.random.default_rng(3)
    x = field(n, rng); mins, maxs = pyramid(x)
    out = []; blocked = 0
    while len(out) < trials:
        s = tuple(int(v) for v in rng.integers(n//8, n - n//8, size=2)); u = tuple(int(v) for v in rng.integers(n//8, n - n//8, size=2))
        if abs(s[0]-u[0]) + abs(s[1]-u[1]) < n//3: continue
        B, _ = widest(x, s, u)
        if min(x[s], x[u]) == B:
            blocked += 1; continue
        cell = min_ring(*low_blocks(mins, maxs, B, 0), s, u, n)
        block = min_ring(*low_blocks(mins, maxs, B, 30), s, u, n)
        sanity = min_ring(*low_blocks(mins, maxs, B - 1, 30), s, u, n)  # connected at B: must find no ring
        out.append((cell, block, sanity))
        print(out[-1], flush=True)
    a = np.array([(c, b) for c, b, _ in out], float)
    print(f"n={n}: median min cell ring {np.median(a[:,0]):.0f}, median min block ring {np.median(a[:,1]):.0f}, ratio {np.median(a[:,1]/a[:,0]):.3f}; sanity rings at B-1 found: {sum(z is not None for *_, z in out)}; blocked-endpoint pairs skipped: {blocked}")
