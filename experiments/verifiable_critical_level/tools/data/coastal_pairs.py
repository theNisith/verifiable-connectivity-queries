"""Query pairs of the coastal workload: s in water (<= -2 m), u on land (>= 1 m), Manhattan distance >= 1200.

  python tools/data/coastal_pairs.py <nola.i16> <out.pairs.txt> [n=30] [seed=2026]

The raster is the 1-arc-second tile N29W091 of the Terrain Tiles dataset
(https://s3.amazonaws.com/elevation-tiles-prod/skadi/N29/N29W091.hgt.gz),
converted with  python tools/to_i16.py N29W091.hgt.gz nola.i16 0 0 3600 3600 1.
"""
import sys

import numpy as np

x = np.fromfile(sys.argv[1], "<i2").reshape(3600, 3600)
n = int(sys.argv[3]) if len(sys.argv) > 3 else 30
rng = np.random.default_rng(int(sys.argv[4]) if len(sys.argv) > 4 else 2026)
water, land = np.argwhere(x <= -2), np.argwhere(x >= 1)
pairs = []
while len(pairs) < n:
    s, u = water[rng.integers(len(water))], land[rng.integers(len(land))]
    if abs(int(s[0]) - int(u[0])) + abs(int(s[1]) - int(u[1])) >= 1200:
        pairs.append((int(s[0]), int(s[1]), int(u[0]), int(u[1])))
open(sys.argv[2], "w").write("".join(f"{a} {b} {c} {d}\n" for a, b, c, d in pairs))
