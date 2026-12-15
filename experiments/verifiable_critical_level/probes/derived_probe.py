"""Ad-hoc derived field f = A - C from two authenticated layers: block certificate with interval bounds
(lo = minA - maxC, hi = maxA - minC) vs the same certificate if the owner had precomputed f exactly."""
import sys, time
import numpy as np
from real_probe import load, high_blocks, corridor, ring_nodes, lowrects, VOID
from hierarchical_probe import pyramid, widest
import fair_bytes as fb

def fair2(nodes, b, top, layers):
    # same model as fair_bytes but summaries carry min/max per layer and raw buckets carry every layer
    raw, summ = set(), set()
    for l, i, j in nodes:
        if l < b: s = b - l; raw.add((b, i >> s, j >> s))
        else: summ.add((l, i, j))
    summ -= raw
    revealed = raw | summ; known = set()
    for l, i, j in revealed:
        while l <= top: known.add((l, i, j)); l, i, j = l + 1, i // 2, j // 2
    need = set()
    for l, i, j in revealed:
        while l < top:
            pi, pj = i // 2, j // 2
            for di in (0, 1):
                for dj in (0, 1):
                    sib = (l, 2 * pi + di, 2 * pj + dj)
                    if sib not in known: need.add(sib)
            l, i, j = l + 1, pi, pj
    return 2 * layers * (4 ** b) * len(raw) + (4 * layers + 2 + 32) * len(summ) + (32 + 4 * layers) * len(need)

def cert(lo, hi, B, s, u, size, cap):
    hb = high_blocks(lo, B, cap); nodes = [hb[1][k] for k in corridor(hb[0], s, u)]
    lb = lowrects(lo, hi, B, cap); r = ring_nodes(lb[0], lb[1], size, s, u)
    if r is None: return None
    return nodes + [lb[2][k] for k in r]

if __name__ == "__main__":
    pa, pc, r0, c0, size, stride, pairs = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:8])
    A = load(pa, r0, c0, size, stride).astype(np.int32); C = load(pc, r0, c0, size, stride).astype(np.int32)
    valid = (A > VOID) & (C > VOID)
    F = np.where(valid, A - C, VOID).astype(np.int32)
    amin, amax = pyramid(np.where(valid, A, VOID)); cmin, cmax = pyramid(np.where(valid, C, 40000))
    _, cmax2 = pyramid(np.where(valid, C, -40000))
    lo = [np.where(a <= VOID, VOID, a - c) for a, c in zip(amin, cmax2)]
    hi = [a - c for a, c in zip(amax, cmin)]
    fmin, fmax = pyramid(F)
    top = size.bit_length() - 1; rng = np.random.default_rng(1); out = []; tries = 0; seen = set()
    print(f"{size}² stride {stride}: valid {valid.mean():.0%}")
    while len(out) < pairs and tries < 3000:
        tries += 1
        s = tuple(int(v) for v in rng.integers(0, size, 2)); u = tuple(int(v) for v in rng.integers(0, size, 2))
        if not (valid[s] and valid[u]) or abs(s[0]-u[0]) + abs(s[1]-u[1]) < size // 3: continue
        w = widest(F, s, u)
        if w is None: continue
        B = int(w[0])
        if B <= VOID or F[s] == B or F[u] == B or B in seen: continue
        seen.add(B); t = time.time()
        exact = cert(fmin, fmax, B, s, u, size, 30); adhoc = cert(lo, hi, B, s, u, size, 30); cell = cert(fmin, fmax, B, s, u, size, 0)
        if exact is None or adhoc is None or cell is None: continue
        be = min(fair2(exact, b, top, 1) for b in range(6)); ba = min(fair2(adhoc, b, top, 2) for b in range(6))
        bc = min(fair2(cell, b, top, 2) for b in range(6))
        out.append((be, ba, bc))
        print(f"  B={B} exact-f blocks {len(exact)} {be} B | ad-hoc blocks {len(adhoc)} {ba} B | 2-layer cell {bc} B | ad-hoc/exact {ba/be:.2f} ad-hoc/cell {ba/bc:.2f} {time.time()-t:.1f}s", flush=True)
    a = np.array(out, float)
    print(f"SUMMARY n={len(a)} median exact {np.median(a[:,0]):.0f} adhoc {np.median(a[:,1]):.0f} cell2 {np.median(a[:,2]):.0f}; adhoc/exact {np.median(a[:,1]/a[:,0]):.2f}; adhoc/cell {np.median(a[:,1]/a[:,2]):.2f}")
