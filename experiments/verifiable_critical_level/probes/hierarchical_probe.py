"""Feasibility probe: resolution-independent (quadtree) certificates vs cell-level chain codes."""
import sys, heapq
import numpy as np
from collections import deque

def field(n, rng, beta=2.2):
    f = np.fft.fftfreq(n)
    k = np.sqrt(f[:, None]**2 + f[None, :]**2); k[0, 0] = 1
    spec = (rng.normal(size=(n, n)) + 1j*rng.normal(size=(n, n))) / k**(beta/1)
    spec[0, 0] = 0
    x = np.fft.ifft2(spec).real
    x = (x - x.min()) / (x.max() - x.min())
    return (x * 10000).astype(np.int32)

def widest(x, s, u):
    n = x.shape[0]; best = {s: x[s]}; parent = {s: None}; heap = [(-x[s], s)]; done = set()
    while heap:
        w, v = heapq.heappop(heap); w = -w
        if v in done: continue
        done.add(v)
        if v == u:
            path = []; 
            while v is not None: path.append(v); v = parent[v]
            return w, path[::-1]
        r, c = v
        for rr, cc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
            if 0 <= rr < n and 0 <= cc < n:
                m = min(w, x[rr, cc])
                if m > best.get((rr, cc), -1):
                    best[(rr, cc)] = m; parent[(rr, cc)] = v; heapq.heappush(heap, (-m, (rr, cc)))

def pyramid(x):
    mins, maxs = [x], [x]
    while mins[-1].shape[0] > 1:
        a, b = mins[-1], maxs[-1]; h = a.shape[0] // 2
        mins.append(a.reshape(h, 2, h, 2).min(axis=(1, 3))); maxs.append(b.reshape(h, 2, h, 2).max(axis=(1, 3)))
    return mins, maxs

def partition(mins, maxs, pred):
    """Maximal aligned blocks (level, i, j) satisfying pred(level,i,j-array); returns id map and blocks list."""
    n = mins[0].shape[0]; ids = -np.ones((n, n), dtype=np.int64); blocks = []
    L = len(mins)
    ok = [pred(l) for l in range(L)]
    covered = [np.zeros_like(ok[l]) for l in range(L)]
    for l in range(L - 1, -1, -1):
        cov = covered[l] if l == L-1 else np.kron(covered[l+1], np.ones((2,2),bool)) if False else None
    # top-down propagation of "an ancestor already maximal"
    anc = np.zeros((1, 1), bool)
    for l in range(L - 1, -1, -1):
        if l < L - 1:
            anc = np.repeat(np.repeat(anc, 2, 0), 2, 1)
        new = ok[l] & ~anc
        for i, j in zip(*np.nonzero(new)):
            s = 1 << l
            ids[i*s:(i+1)*s, j*s:(j+1)*s] = len(blocks); blocks.append((l, i, j))
        anc = anc | ok[l]
    return ids, blocks

def corridor(mins, maxs, B, s, u):
    ids, blocks = partition(mins, maxs, lambda l: mins[l] >= B)
    n = ids.shape[0]
    adj = {}
    for a, b in ((ids[:, :-1], ids[:, 1:]), (ids[:-1, :], ids[1:, :])):
        m = (a >= 0) & (b >= 0) & (a != b)
        for p, q in set(zip(a[m].tolist(), b[m].tolist())):
            adj.setdefault(p, set()).add(q); adj.setdefault(q, set()).add(p)
    src, dst = ids[s], ids[u]
    prev = {src: None}; dq = deque([src])
    while dq:
        v = dq.popleft()
        if v == dst: break
        for w in adj.get(v, ()):
            if w not in prev: prev[w] = v; dq.append(w)
    hops = 0; v = dst
    while prev[v] is not None: v = prev[v]; hops += 1
    return hops + 1, len(blocks)

def barrier_nodes(x, mins, maxs, B, s, u):
    """Count maximal low blocks (max<=B) needed to cover a minimum cell separator (flood-fill boundary of s-side)."""
    n = x.shape[0]
    act = x > B
    seen = np.zeros((n, n), bool); seen[s] = True; dq = deque([s])
    while dq:
        r, c = dq.popleft()
        for rr, cc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
            if 0 <= rr < n and 0 <= cc < n and act[rr, cc] and not seen[rr, cc]:
                seen[rr, cc] = True; dq.append((rr, cc))
    if seen[u]: return None
    ring = np.zeros((n, n), bool)
    for dr, dc in ((1,0),(-1,0),(0,1),(0,-1)):
        sh = np.roll(np.roll(seen, dr, 0), dc, 1)
        ring |= sh & ~seen & ~act
    ids, blocks = partition(mins, maxs, lambda l: maxs[l] <= B)
    touched = set(ids[ring].tolist()); touched.discard(-1)
    return int(ring.sum()), len(touched)

if __name__ == '__main__':
    n = int(sys.argv[1]); trials = int(sys.argv[2])
    rng = np.random.default_rng(3)
    x = field(n, rng); mins, maxs = pyramid(x)
    rows = []
    for _ in range(trials):
        s = tuple(int(v) for v in rng.integers(n//8, n - n//8, size=2)); u = tuple(int(v) for v in rng.integers(n//8, n - n//8, size=2))
        if abs(s[0]-u[0]) + abs(s[1]-u[1]) < n//3: continue
        B, path = widest(x, s, u)
        hops, nb = corridor(mins, maxs, B, s, u)
        bar = barrier_nodes(x, mins, maxs, B + 1, s, u)
        rows.append((len(path), hops, bar))
    a = np.array([(r[0], r[1]) for r in rows])
    print(f"n={n} pairs={len(rows)} median path cells {np.median(a[:,0]):.0f}  corridor nodes {np.median(a[:,1]):.0f}  ratio {np.median(a[:,1]/a[:,0]):.3f}")
    b = np.array([r[2] for r in rows if r[2]])
    if len(b): print(f"barrier cells median {np.median(b[:,0]):.0f}  barrier low-nodes median {np.median(b[:,1]):.0f}  ratio {np.median(b[:,1]/b[:,0]):.3f}")
