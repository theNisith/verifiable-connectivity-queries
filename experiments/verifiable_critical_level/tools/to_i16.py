"""Convert a source raster to the native engine's input: raw little-endian int16, row-major, VOID = -32768.

  python tools/to_i16.py <in.hgt.gz | in.hgt | oisst.nc> <out.i16> [row0 col0 rows cols stride]
Prints "rows cols" of the written raster. SRTM HGT voids (-32768) and OISST fill values become VOID;
OISST is flipped north-up.
"""
import gzip
import sys

import numpy as np

VOID = -32768


def load(path):
    if path.endswith(".hgt.gz") or path.endswith(".hgt"):
        raw = gzip.open(path).read() if path.endswith(".gz") else open(path, "rb").read()
        side = int(round((len(raw) // 2) ** 0.5))
        return np.frombuffer(raw, dtype=">i2").reshape(side, side).astype(np.int16)
    if path.endswith(".nc"):
        import netCDF4
        ds = netCDF4.Dataset(path)
        v = ds.variables["sst"]
        v.set_auto_maskandscale(False)
        x = np.asarray(v[0, 0]).astype(np.int16)
        x[x == np.int16(v._FillValue)] = VOID
        return x[::-1].copy()
    raise SystemExit("unsupported input " + path)


if __name__ == "__main__":
    x = load(sys.argv[1])
    if len(sys.argv) > 3:
        r0, c0, rows, cols, stride = map(int, sys.argv[3:8])
        x = x[r0:r0 + rows * stride:stride, c0:c0 + cols * stride:stride]
    x.astype("<i2").tofile(sys.argv[2])
    print(x.shape[0], x.shape[1])
