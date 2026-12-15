"""Mask layer for the multilayer experiment: 1 where a cell is more than <dist> cells from land or missing data.

  python tools/data/offshore_mask.py <sst.i16> <rows> <cols> <dist> <out.i16>
"""
import sys

import numpy as np
from scipy.ndimage import distance_transform_edt

sst, rows, cols, dist, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
ocean = np.fromfile(sst, "<i2").reshape(rows, cols) != -32768
(distance_transform_edt(ocean) > dist).astype("<i2").tofile(out)
