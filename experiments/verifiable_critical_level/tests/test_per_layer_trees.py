"""Tests of the design alternative with one Merkle quadtree per layer (native/per_layer_trees.cpp).

On random small grids, both verifiers must accept every certificate, the level must equal the Python oracle's, and no random bit
flip may lead to a wrong level.

Run from experiments/verifiable_critical_level:  python -m unittest tests.test_per_layer_trees -v
"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_native import VOID, derived, expected_level

NATIVE = Path(__file__).resolve().parent.parent / "native"


class PerLayerTreeTests(unittest.TestCase):
    def test_random_grids(self):
        rng = np.random.default_rng(12)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            exe = tmp / "per_layer_trees.exe"
            for cxx in ("g++", "clang++"):
                try:
                    subprocess.run([cxx, "-O2", "-std=c++17", "-o", str(exe), str(NATIVE / "per_layer_trees.cpp")], check=True, capture_output=True)
                    break
                except FileNotFoundError:
                    continue
            else:
                self.skipTest("no g++ or clang++")
            flips = np.zeros(3, int)
            for _ in range(40):
                rows, cols, m = int(rng.integers(3, 21)), int(rng.integers(3, 21)), int(rng.integers(1, 5))
                layers = rng.integers(-3, 9, (m, rows, cols)).astype("<i2")
                layers[rng.random(layers.shape) < 0.05] = VOID
                w = rng.integers(-2, 3, m)
                w[0] = w[0] or 1
                mask = int(rng.integers(1, m)) if m > 1 and rng.random() < 0.4 else -1
                if mask > 0:
                    w[mask] = 0
                for k in range(m):
                    layers[k].tofile(tmp / f"{k}.i16")
                pairs = [tuple(int(rng.integers(x)) for x in (rows, cols, rows, cols)) for _ in range(12)]
                (tmp / "pairs.txt").write_text("".join("%d %d %d %d\n" % p for p in pairs))
                spec = ",".join(map(str, w)) + (f";0;{mask}" if mask > 0 else "")
                r = subprocess.run([str(exe), str(rows), str(cols), str(int(rng.integers(1, 4))), spec, str(tmp / "pairs.txt"), "10",
                                    *(str(tmp / f"{k}.i16") for k in range(m))], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                f, valid = derived(list(layers), [int(x) for x in w], 0, mask)
                q = [json.loads(x) for x in r.stdout.splitlines()][1:]
                self.assertEqual(len(q), len(pairs))
                for p, d in zip(pairs, q):
                    self.assertTrue(d["joint_ok"] and d["split_ok"], (spec, p))
                    self.assertEqual(d["B"], expected_level(f, p[:2], p[2:], valid), (spec, p))
                    flips += d["flips"]
            self.assertEqual(flips[2], 0)
            self.assertGreater(flips[0], 0.9 * flips.sum())


if __name__ == "__main__":
    unittest.main()
