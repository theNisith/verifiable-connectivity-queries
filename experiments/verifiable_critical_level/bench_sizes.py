"""Indicative E1/E2 on synthetic smooth fields (development only; real data runs on the device)."""
import sys, time
import numpy as np
from vcl.archive import Archive
from vcl.certificate import Checker, certify

def smooth_field(rng, n, octaves=5):
    f = np.zeros((n, n))
    for k in range(octaves):
        m = 2 ** (k + 2)
        coarse = rng.normal(size=(m, m)) / (k + 1)
        f += np.kron(coarse, np.ones((n // m, n // m)))[:n, :n]
    return (f * 100).astype(np.int16)

n, side, pairs = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
rng = np.random.default_rng(1)
values = smooth_field(rng, n)
mask = np.ones_like(values, bool)
arch = Archive(values, mask, side)
chk = Checker(arch.root, values.shape, side)
total_payload = sum(map(len, arch.payloads))
rows = []
for _ in range(pairs):
    s = tuple(int(x) for x in rng.integers(n, size=2)); u = tuple(int(x) for x in rng.integers(n, size=2))
    sizes = {}
    for pm, bm in (("first", "component"), ("tile", "mincut")):
        t0 = time.perf_counter(); c = certify(arch, s, u, pm, bm); t1 = time.perf_counter()
        B = chk.check(c); t2 = time.perf_counter()
        sizes[pm + "/" + bm] = (c.size(), len(c.barrier), len(c.evidence), t2 - t1)
    rows.append(sizes)
for key in rows[0]:
    vals = np.array([r[key][0] for r in rows])
    print(f"{key:18s} median bytes {np.median(vals):9.0f}  edges {np.median([r[key][1] for r in rows]):6.0f}  tiles {np.median([r[key][2] for r in rows]):5.0f}  verify ms {1000*np.median([r[key][3] for r in rows]):.1f}")
ratio = np.array([r["tile/mincut"][0] / r["first/component"][0] for r in rows])
print("median size ratio optimised/naive", round(float(np.median(ratio)), 3))
print("whole archive payload bytes", total_payload)
