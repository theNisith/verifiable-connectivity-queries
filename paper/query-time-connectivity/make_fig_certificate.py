"""Figure: one real certificate on the 2015 heatwave field (SST - P90). Needs the two layers and a VCL_DUMP file.

  python make_fig_certificate.py <sst.i16> <p90.i16> <dump.json> sr sc ur uc <out.pdf>
"""
import json, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

R, C = 1799, 3600
a = np.fromfile(sys.argv[1], "<i2").reshape(R, C).astype(float)
c = np.fromfile(sys.argv[2], "<i2").reshape(R, C).astype(float)
d = json.load(open(sys.argv[3]))
sr, sc, ur, uc = map(int, sys.argv[4:8])
f = np.where((a == -32768) | (c == -32768), np.nan, (a - c) / 1000.0)
B = d["B"] / 1000.0
fig, (ax, az) = plt.subplots(1, 2, figsize=(7.2, 2.9), dpi=200, gridspec_kw=dict(width_ratios=[2.1, 1]))
cmap = plt.get_cmap("RdBu_r").copy(); cmap.set_bad("#d9d9d9")
im = ax.imshow(f, cmap=cmap, vmin=-4, vmax=4, interpolation="nearest")
ax.contour(np.nan_to_num(f, nan=-99), levels=[B], colors="k", linewidths=0.3)
def draw(blocks, color, lw, ax):
    for blk in blocks:
        if blk[0] < 0:
            continue
        l, i, j = blk; s = 1 << l
        ax.add_patch(Rectangle((j * s - 0.5, i * s - 0.5), s, s, fill=False, edgecolor=color, linewidth=lw))
for axx in (ax, az):
    if axx is az:
        axx.imshow(f, cmap=cmap, vmin=-4, vmax=4, interpolation="nearest")
        axx.contour(np.nan_to_num(f, nan=-99), levels=[B], colors="k", linewidths=0.4)
    draw(d["corridor"], "#00a000", 0.6, axx)
    draw(d["ring"], "#ff00ff", 0.9, axx)
    axx.plot([sc, uc, uc], [sr, sr, ur], ls="--", color="k", lw=0.6)
    axx.plot([sc], [sr], "o", color="yellow", mec="k", ms=5); axx.plot([uc], [ur], "s", color="yellow", mec="k", ms=5)
    axx.set_xticks([]); axx.set_yticks([])
ax.set_xlim(-0.5, C - 0.5); ax.set_ylim(R - 0.5, -0.5)
rb = [b for b in d["ring"] if b[0] >= 0]
r0 = min(b[1] << b[0] for b in rb); r1 = max((b[1] + 1) << b[0] for b in rb)
c0 = min(b[2] << b[0] for b in rb); c1 = max((b[2] + 1) << b[0] for b in rb)
pad = max(r1 - r0, c1 - c0) // 2 + 8
cy, cx = (r0 + r1) / 2, (c0 + c1) / 2
az.set_xlim(cx - pad, cx + pad); az.set_ylim(cy + pad, cy - pad)
ax.add_patch(Rectangle((cx - pad, cy - pad), 2 * pad, 2 * pad, fill=False, edgecolor="k", lw=0.8))
az.set_title("zoom: separating ring at $B+1$", fontsize=7)
cb = fig.colorbar(im, ax=[ax, az], fraction=0.03, pad=0.01); cb.set_label("SST $-$ P90 (°C)", fontsize=7); cb.ax.tick_params(labelsize=6)
ax.set_title(f"B = {B:+.3f} °C: corridor {len(d['corridor'])} blocks (green), ring {len(rb)} blocks (magenta), {d['bytes']:,} bytes", fontsize=7)
fig.savefig(sys.argv[8], bbox_inches="tight", dpi=600)
