"""Build the two heatwave layers for a window of several MUR chunks (added larger-window test).

  python tools/data/mur_window.py <workdir> <outdir> <YYYY-MM-DD> <processes>

Runs mur_fetch.py and mur_layers.py unchanged for every chunk of window D (lat chunks 1-8, lon chunks 8, 9, 0, 1,
which are contiguous across the 180th meridian), deletes the raw chunks after use, and joins the tiles into
<outdir>/<window>_sst.i16 and <outdir>/<window>_p90.i16 for the nested windows of
preregistration/larger_window_2015.md. Rows run from north to south, columns from west to east.
"""
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
R, C = 1799, 3600
WINDOWS = {"A": ([7], [1]), "B": ([7, 6], [0, 1]), "C": ([7, 6, 5, 4], [8, 9, 0, 1]),
           "D": ([8, 7, 6, 5, 4, 3, 2, 1], [8, 9, 0, 1])}  # latitude chunks listed from north to south


def tile(work, target, la, lo):
    out = work / f"t_{la}_{lo}"
    if not (out / "done").exists():
        raw = work / f"raw_{la}_{lo}"
        subprocess.run([sys.executable, str(HERE / "mur_fetch.py"), str(raw), str(la), str(lo), target], check=True, stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable, "-W", "ignore", str(HERE / "mur_layers.py"), str(raw), str(la), str(lo), target, str(out), "p90"],
                       check=True, stdout=subprocess.DEVNULL)
        shutil.rmtree(raw)
        (out / "done").touch()
    print("tile", la, lo, flush=True)


def main():
    work, out, target, procs = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    las, los = WINDOWS["D"]
    with ThreadPoolExecutor(procs) as ex:
        list(ex.map(lambda a: tile(work, target, *a), [(la, lo) for la in las for lo in los]))
    y, m, d = target.split("-")
    for w, (las, los) in WINDOWS.items():
        for name, src in (("sst", f"sst_{y}{m}{d}.i16"), ("p90", f"p90_{m}{d}.i16")):
            a = np.empty((R * len(las), C * len(los)), "<i2")
            for i, la in enumerate(las):
                for j, lo in enumerate(los):
                    a[i * R:(i + 1) * R, j * C:(j + 1) * C] = np.fromfile(work / f"t_{la}_{lo}" / src, "<i2").reshape(R, C)
            a.tofile(out / f"{w}_{name}.i16")
        print(w, a.shape, flush=True)


if __name__ == "__main__":
    main()
