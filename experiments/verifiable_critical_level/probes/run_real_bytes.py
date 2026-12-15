"""Export development rasters, build and run real_bytes_probe, summarise. Run from the repo root.

Only development sources: SRTM tiles N36W113 / N46E012 and OISST days already used in earlier studies.
"""
import gzip, io, subprocess, sys, zlib
from pathlib import Path
import numpy as np
from netCDF4 import Dataset

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "results" / "real_bytes_probe"
OUT.mkdir(parents=True, exist_ok=True)

def dem(tile, extent, stride):
    a = np.frombuffer(gzip.decompress((ROOT / "data/raw" / f"{tile}.hgt.gz").read_bytes()), ">i2").reshape(3601, 3601)
    r0 = (3600 - extent) // 2
    a = a[r0:r0 + extent:stride, r0:r0 + extent:stride].astype(np.int16)
    out = np.where(a == -32768, -32768, -a).astype(np.int16)  # flooding from below = superlevel of -height
    return out

def sst(day, n):
    with Dataset(ROOT / "data/raw" / f"oisst-avhrr-v02r01.{day}.nc") as d:
        v = d.variables["sst"][0, 0]
        a = np.ma.filled(np.ma.round(v * 100), -32768).astype(np.int16)
    return a[104:104 + n, 380:380 + n].copy()

CASES = [(f"{t}-{n}", dem(t, 2048, 2048 // n)) for t in ("N36W113", "N46E012") for n in (256, 512, 1024)]
CASES += [(f"sst{d}-512", sst(d, 512)) for d in ("20240315", "20250915")]

def build():
    vswhere = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    vs = subprocess.check_output([str(vswhere), "-latest", "-products", "*", "-property", "installationPath"], text=True).strip()
    src = Path(__file__).with_name("real_bytes_probe.cpp")
    bat = OUT / "build.bat"
    bat.write_text(f'@call "{vs}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n@cl /nologo /std:c++17 /O2 /EHsc /Fo"{OUT}\\probe.obj" /Fe"{OUT}\\probe.exe" "{src}"\n')
    subprocess.run(["cmd", "/d", "/c", str(bat)], check=True)

build()
queries = int(sys.argv[1]) if len(sys.argv) > 1 else 12
tiles = [int(a) for a in sys.argv[2].split(",")] if len(sys.argv) > 2 else [8]
PACK = ["packed"] if "--packed" in sys.argv else []
sys.argv = [a for a in sys.argv if a != "--packed"]
if len(sys.argv) > 3:
    CASES = [c for c in CASES if c[0] in sys.argv[3].split(",")]
print("case | tile | kind | n | median bytes A naive | B tile | C block | B/A | C/A | C/B | whole raster zlib | C/zlib")
for name, grid in CASES:
    n = grid.shape[0]
    path = OUT / f"{name}.bin"
    grid.tofile(path)
    z = len(zlib.compress(grid.tobytes(), 9))
    for tile in tiles:
        run = subprocess.run([str(OUT / "probe.exe"), str(path), str(n), str(queries), "11", str(tile), *PACK], capture_output=True, text=True, check=True)
        (OUT / f"{name}-t{tile}{'-packed' if PACK else ''}.csv").write_text(run.stdout)
        rows = np.genfromtxt(io.StringIO(run.stdout), delimiter=",", names=True, ndmin=1)
        for kind, flag in (("ring", 0), ("endpoint", 1)):
            ok = rows[(rows["limited"] == flag) & (rows["A"] > 0) & (rows["B_tile"] > 0) & (rows["C_block"] > 0)]
            if not len(ok):
                print(name, tile, kind, "no usable queries", run.stderr.strip()); continue
            med = lambda v: float(np.median(v))
            print(f"{name} | {tile} | {kind} | {len(ok)} | {med(ok['A']):.0f} | {med(ok['B_tile']):.0f} | {med(ok['C_block']):.0f} | "
                  f"{med(ok['B_tile']/ok['A']):.2f} | {med(ok['C_block']/ok['A']):.2f} | {med(ok['C_block']/ok['B_tile']):.2f} | {z} | {med(ok['C_block'])/z:.3f}   [{run.stderr.strip()}]", flush=True)
