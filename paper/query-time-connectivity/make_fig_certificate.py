"""Figure: the certificates of 17 and 18 September 2014 in the field SST - P90 (published-claim test).

  python make_fig_certificate.py <layer dir of run_published_claim.py> <17.json> <18.json> <out.pdf>

The JSON files are the block lists that `vcl_native prove` writes with VCL_DUMP for the main pair of the test.
"""
import json
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
matplotlib.rcParams.update({"pdf.fonttype": 42, "font.family": "DejaVu Sans", "hatch.linewidth": 0.4})  # TrueType fonts
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

R, C, S, U = 1799, 3600, (892, 149), (929, 1962)
cmap = LinearSegmentedColormap.from_list("anomaly", ["#1f4e8c", "#7f9fc4", "#c3c8d1", "#ecd09e", "#fff3c0"])  # reads in grayscale
cmap.set_bad("white")
fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.75), dpi=200, constrained_layout=True)
for ax, day, path in zip(axes, ("17", "18"), sys.argv[2:4]):
    a, c = (np.fromfile(f"{sys.argv[1]}/201409{day}_{k}.i16", "<i2").reshape(R, C).astype(float) for k in ("sst", "p90"))
    d = json.load(open(path))
    f = np.where((a == -32768) | (c == -32768), np.nan, (a - c) / 1000.0)
    im = ax.imshow(f, cmap=cmap, vmin=-3, vmax=3, interpolation="nearest")
    ax.contour(np.nan_to_num(f, nan=-99), levels=[0], colors="k", linewidths=0.25)
    for key, color, hatch in (("ring", "#b0006f", "//////"), ("corridor", "#005a00", None)):
        for blk in d[key]:
            if blk[0] >= 0:
                s = 1 << blk[0]
                ax.add_patch(Rectangle((blk[2] * s - 0.5, blk[1] * s - 0.5), s, s, fill=False, edgecolor=color, linewidth=0.7, hatch=hatch))
    ax.plot([S[1]], [S[0]], "o", color="yellow", mec="k", ms=5)
    ax.plot([U[1]], [U[0]], "s", color="yellow", mec="k", ms=5)
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_xlim(-0.5, 2399.5); ax.set_ylim(R - 0.5, -0.5)
    word = "not joined" if d["B"] < 1 else "joined"
    ax.set_title(f"({'ab'[int(day) - 17]}) {day} September: {word}, $B={d['B'] / 1000:+.3f}$ °C", fontsize=8)
handles = [Line2D([], [], marker="o", color="yellow", mec="k", ls="", ms=5, label="Offshore cell"), Line2D([], [], marker="s", color="yellow", mec="k", ls="", ms=5, label="Shelf cell"),
           Patch(fill=False, ec="#005a00", label="Corridor"), Patch(fill=False, ec="#b0006f", hatch="//////", label="Ring")]
axes[0].legend(handles=handles, loc="lower left", fontsize=6.5, framealpha=0.95)
cb = fig.colorbar(im, ax=axes, fraction=0.025, pad=0.01)
cb.set_label("SST $-$ $P_{90}$ (°C)", fontsize=7); cb.ax.tick_params(labelsize=6.5)
fig.savefig(sys.argv[4], bbox_inches="tight", dpi=400)
