"""For each case, compare the block certificate with the tile certificate, each at its own best tile size."""
import sys
rows = {}
for line in open(sys.argv[1]):
    f = [a.strip() for a in line.split("|")]
    if len(f) > 8 and f[1].isdigit():
        r = rows.setdefault((f[0], f[2]), {"B": [], "C": []})
        r["B"].append((int(f[5]), int(f[1]))); r["C"].append((int(f[6]), int(f[1])))
print("case | query kind | best tile cert bytes (tile) | best block cert bytes (tile) | block/tile")
for (case, kind), r in rows.items():
    (b, bt), (c, ct) = min(r["B"]), min(r["C"])
    print(f"{case} | {kind} | {b} ({bt}) | {c} ({ct}) | {c / b:.2f}")
