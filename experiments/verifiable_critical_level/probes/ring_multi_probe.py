import sys, time
import numpy as np
from hierarchical_probe import field, pyramid, widest
from ring_probe import low_blocks, min_ring
n = int(sys.argv[1]); seeds = int(sys.argv[2]); per = int(sys.argv[3])
rows = []
for seed in range(seeds):
    rng = np.random.default_rng(100 + seed); x = field(n, rng); mins, maxs = pyramid(x)
    got, tries, saddles = 0, 0, set()
    while got < per and tries < 300:
        tries += 1
        s = tuple(int(v) for v in rng.integers(n//8, n - n//8, size=2)); u = tuple(int(v) for v in rng.integers(n//8, n - n//8, size=2))
        if abs(s[0]-u[0]) + abs(s[1]-u[1]) < n//3: continue
        B, _ = widest(x, s, u)
        if min(x[s], x[u]) == B or B in saddles: continue
        saddles.add(B)
        t = time.time()
        cell = min_ring(*low_blocks(mins, maxs, B, 0), s, u, n)
        block = min_ring(*low_blocks(mins, maxs, B, 30), s, u, n)
        rows.append((seed, B, cell, block)); got += 1
        print(rows[-1], f"{time.time()-t:.1f}s", flush=True)
a = np.array([(c, b) for *_, c, b in rows if c], float)
print(f"n={n} distinct saddles={len(a)} median cell ring {np.median(a[:,0]):.0f} median block ring {np.median(a[:,1]):.0f} median ratio {np.median(a[:,1]/a[:,0]):.3f} (p25 {np.percentile(a[:,1]/a[:,0],25):.3f}, p75 {np.percentile(a[:,1]/a[:,0],75):.3f})")
