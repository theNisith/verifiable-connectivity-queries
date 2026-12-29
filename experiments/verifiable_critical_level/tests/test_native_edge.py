"""Targeted edge-case regressions for the native prover and verifier (native/vcl_native.cpp).

These complement tests/test_native.py with boundary cases: identical endpoints,
non-square and non-power-of-two rasters (padding), constant and mask-only fields, voids mixed with negative
weights, disconnected defined terminals, extreme field coefficients, diagonal and boundary-touching separators,
and malformed or out-of-range verifier input. Every accepted answer is compared with the independent Python
oracle; every malformed input must end in a clean REJECT.

Run from experiments/verifiable_critical_level:  python -m unittest tests.test_native_edge -v
Set VCL_EXE to test a prebuilt binary (for example one built with -fsanitize=address,undefined).
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_native import EXE, NEG, VOID, bench, build, derived, expected_level, field, replace_B, varint, write_layers


def all_pairs(rows, cols):
    cells = [(r, c) for r in range(rows) for c in range(cols)]
    return [(s, u) for s in cells for u in cells]


class NativeEdgeCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def check(self, tmp, layers, spec, weights, pairs, c=0, mask=-1, formats=((0, "cell"), (1, "tile"), (1, "block"), (2, "block"))):
        f, valid = derived(layers, weights, c, mask)
        n = 0
        for b, cap in formats:
            _, res = bench(tmp, layers[0], b, cap, pairs, spec, layers)
            self.assertEqual(len(res), len(pairs))
            for (s, u), r in zip(pairs, res):
                self.assertNotIn("error", r, (spec, b, cap, s, u, r))
                self.assertTrue(r["ok"], (spec, b, cap, s, u, r))
                self.assertEqual(r["B"], expected_level(f, s, u, valid), (spec, b, cap, s, u))
                n += 1
        return n

    def test_same_endpoint(self):
        # s == u: B is the cell's own value when it is valid and "not connected" when it is void or masked out.
        rng = np.random.default_rng(1)
        with tempfile.TemporaryDirectory() as tmp:
            x = field(rng, 9, 11, void=0.25)
            m = (rng.random((9, 11)) > 0.3).astype(np.int16)
            pairs = [((r, c), (r, c)) for r in range(9) for c in range(11)]
            n = self.check(tmp, [x], "1", [1], pairs)
            n += self.check(tmp, [x, m], "1,0;0;1", [1, 0], pairs, 0, 1)
            f, valid = derived([x], [1])
            for (s, _) in pairs:
                self.assertEqual(expected_level(f, s, s, valid), int(f[s]) if valid[s] else NEG)
        print(f"\n[edge] same endpoint: {n} certificates", file=sys.stderr)

    def test_padding_of_thin_and_odd_rasters(self):
        # The raster is padded with VOID to a 2^L square; padding must never connect or separate anything.
        rng = np.random.default_rng(2)
        n = 0
        with tempfile.TemporaryDirectory() as tmp:
            for rows, cols in ((1, 1), (1, 9), (9, 1), (2, 17), (17, 2), (5, 7), (3, 16), (16, 3), (17, 17)):
                x = field(rng, rows, cols, void=0.1, spread=12)
                pairs = all_pairs(rows, cols) if rows * cols <= 40 else \
                    [((int(rng.integers(rows)), int(rng.integers(cols))), (int(rng.integers(rows)), int(rng.integers(cols))))
                     for _ in range(60)]
                n += self.check(tmp, [x], "1", [1], pairs)
        print(f"\n[edge] padding: {n} certificates", file=sys.stderr)

    def test_constant_and_mask_only_fields(self):
        # All-zero weights give a constant field c on the valid cells; a mask-only field is the same with a mask.
        rng = np.random.default_rng(3)
        n = 0
        with tempfile.TemporaryDirectory() as tmp:
            a = field(rng, 8, 8, void=0.0)
            c = field(rng, 8, 8, void=0.0)
            m = (rng.random((8, 8)) > 0.35).astype(np.int16)
            pairs = all_pairs(8, 8)
            n += self.check(tmp, [a, c], "0,0;0;-1", [0, 0], pairs, 0, -1)
            n += self.check(tmp, [a, c], "0,0;-17;-1", [0, 0], pairs, -17, -1)
            n += self.check(tmp, [a, c, m], "0,0,0;5;2", [0, 0, 0], pairs, 5, 2)
        print(f"\n[edge] constant and mask-only fields: {n} certificates", file=sys.stderr)

    def test_voids_with_negative_weights(self):
        # A void in any layer with a nonzero weight makes the cell inactive, whatever the sign of the weight.
        rng = np.random.default_rng(4)
        n = 0
        with tempfile.TemporaryDirectory() as tmp:
            for trial in range(6):
                rows, cols = int(rng.integers(5, 14)), int(rng.integers(5, 14))
                a = field(rng, rows, cols, void=0.2)
                c = field(rng, rows, cols, void=0.2)
                pairs = [((int(rng.integers(rows)), int(rng.integers(cols))), (int(rng.integers(rows)), int(rng.integers(cols))))
                         for _ in range(30)]
                for spec, w, off in (("-1,-1;0", [-1, -1], 0), ("-3,2;100", [-3, 2], 100), ("0,-1;-5", [0, -1], -5)):
                    n += self.check(tmp, [a, c], spec, w, pairs, off, -1)
        print(f"\n[edge] voids with negative weights: {n} certificates", file=sys.stderr)

    def test_disconnected_valid_terminals(self):
        # Two valid regions separated by a full void wall (straight, and diagonal, which 4-connectivity cannot cross).
        rng = np.random.default_rng(5)
        n = 0
        with tempfile.TemporaryDirectory() as tmp:
            x = field(rng, 12, 12, void=0.0) + 100
            straight = x.copy(); straight[:, 6] = VOID
            diag = x.copy()
            for r in range(12):
                diag[r, r] = VOID
            low = x.copy(); low[:, 5] = -32767  # valid but lowest possible value: connected only at the bottom level
            for grid in (straight, diag, low):
                pairs = [((int(rng.integers(12)), int(rng.integers(12))), (int(rng.integers(12)), int(rng.integers(12))))
                         for _ in range(60)]
                n += self.check(tmp, [grid], "1", [1], pairs)
            f, valid = derived([straight], [1])
            self.assertEqual(expected_level(f, (0, 0), (0, 11), valid), NEG)
        print(f"\n[edge] disconnected terminals: {n} certificates", file=sys.stderr)

    def test_boundary_and_corner_rings(self):
        # Separators that touch the raster edge or close through a corner, so the ring passes through the exterior.
        n = 0
        with tempfile.TemporaryDirectory() as tmp:
            size = 16
            base = np.full((size, size), 500, np.int16)
            cases = []
            g = base.copy(); g[:, 8] = 100; cases.append(g)                      # edge-to-edge wall
            g = base.copy(); g[np.arange(size), np.arange(size)] = 100; cases.append(g)  # corner-to-corner diagonal
            g = base.copy(); g[0:5, 4] = 100; g[4, 0:5] = 100; cases.append(g)   # pocket closed by the top-left corner
            g = base.copy(); g[3:9, 3] = g[3:9, 8] = 100; g[3, 3:9] = g[8, 3:9] = 100; cases.append(g)  # interior ring
            pairs = [((0, 0), (15, 15)), ((1, 1), (14, 2)), ((0, 15), (15, 0)), ((5, 5), (12, 12)), ((2, 2), (6, 6)),
                     ((0, 0), (0, 15)), ((15, 0), (0, 15)), ((5, 5), (6, 6))]
            for g in cases:
                n += self.check(tmp, [g], "1", [1], pairs, formats=((0, "cell"), (1, "tile"), (2, "block"), (3, "block")))
        print(f"\n[edge] boundary and corner rings: {n} certificates", file=sys.stderr)

    def test_extreme_coefficients(self):
        # Largest supported weights and offsets still give exact answers; one step beyond is refused.
        rng = np.random.default_rng(6)
        n = 0
        with tempfile.TemporaryDirectory() as tmp:
            a = field(rng, 7, 7, void=0.1, spread=40000 // 4) - 2000
            c = field(rng, 7, 7, void=0.1, spread=40000 // 4) - 2000
            a[0, 0] = 32767; c[0, 1] = -32767
            pairs = all_pairs(7, 7)[::3]
            for spec, w, off in (("65535;0", [65535], 0), ("-65535;0", [-65535], 0), ("32767,-32767;0", [32767, -32767], 0),
                                 ("1;2147450000", [1], 2147450000), ("1;-2147450000", [1], -2147450000)):
                layers = [a] if len(w) == 1 else [a, c]
                n += self.check(tmp, layers, spec, w, pairs, off, -1, formats=((0, "cell"), (1, "block")))
            pf = Path(tmp) / "p.txt"; pf.write_text("0 0 6 6\n")
            for spec, nl in (("65536", 1), ("-65536", 1), ("32768,-32768", 2), ("1;2147450880", 1), ("1;-2147450880", 1),
                             ("1,1", 1), ("1;0;3", 1)):
                r = subprocess.run([str(EXE), "bench", "7", "7", "1", "block", spec, str(pf), *write_layers(tmp, [a] * nl)],
                                   capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0, (spec, r.stdout))
        print(f"\n[edge] extreme coefficients: {n} certificates, 7 out-of-range specs refused", file=sys.stderr)


class NativeVerifierInputTests(unittest.TestCase):
    """Out-of-range queries, headers and manifests are rejected; they never crash or return a wrong answer."""

    @classmethod
    def setUpClass(cls):
        build()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        n = 16
        yy, xx = np.mgrid[0:n, 0:n]
        self.x = (500 + 200 * np.sin(yy / 3.0) * np.cos(xx / 4.0)).astype(np.int16)
        self.s, self.u = (1, 1), (14, 13)
        t = Path(self.tmp.name)
        self.man, self.cert = t / "m.txt", t / "c.bin"
        subprocess.run([str(EXE), "prove", str(n), str(n), "2", "block", "1", *map(str, (*self.s, *self.u)),
                        str(self.man), str(self.cert), *write_layers(self.tmp.name, [self.x])], check=True, capture_output=True)
        self.truth = expected_level(self.x, self.s, self.u)

    def tearDown(self):
        self.tmp.cleanup()

    def run_verify(self, man, cert, field, s, u):
        r = subprocess.run([str(EXE), "verify", str(man), str(cert), field, *map(str, (*s, *u))],
                           capture_output=True, text=True, timeout=10)
        self.assertIn(r.returncode, (0, 2, 3), (r.stdout, r.stderr))  # 0 accept, 3 reject, 2 refused input; never a signal
        return int(r.stdout.split()[1]) if r.returncode == 0 else None

    def test_valid_certificate_accepts(self):
        self.assertEqual(self.run_verify(self.man, self.cert, "1", self.s, self.u), self.truth)

    def test_query_outside_raster(self):
        for s, u in (((-1, 1), self.u), ((1, -1), self.u), (self.s, (16, 13)), (self.s, (14, 16)),
                     ((2 ** 31 - 1, 0), self.u), ((-2 ** 31, 0), self.u)):
            self.assertIsNone(self.run_verify(self.man, self.cert, "1", s, u), (s, u))

    def test_out_of_range_B(self):
        data = self.cert.read_bytes()
        bad = Path(self.tmp.name) / "bad.bin"
        for B in (NEG - 1, NEG + 1, -32769, 32768, 2 ** 31 - 1, 2 ** 31, 2 ** 40, -2 ** 40, 2 ** 62):
            bad.write_bytes(replace_B(data, B))
            self.assertIn(self.run_verify(self.man, bad, "1", self.s, self.u), (None, self.truth), B)
        bad.write_bytes(replace_B(data, self.truth))
        self.assertEqual(self.run_verify(self.man, bad, "1", self.s, self.u), self.truth)

    def test_bad_kind_byte(self):
        data = bytearray(self.cert.read_bytes())
        bad = Path(self.tmp.name) / "bad.bin"
        for kind in (3, 7, 255):
            data[4] = kind
            bad.write_bytes(bytes(data))
            self.assertIsNone(self.run_verify(self.man, bad, "1", self.s, self.u), kind)

    def test_wrong_manifest(self):
        t = Path(self.tmp.name)
        rows, cols, L, b, m, root = self.man.read_text().split()
        variants = {
            "root": f"{rows} {cols} {L} {b} {m} {('0' if root[0] != '0' else '1') + root[1:]}",
            "rows": f"{int(rows) - 1} {cols} {L} {b} {m} {root}",
            "level": f"{rows} {cols} {int(L) + 1} {b} {m} {root}",
            "bucket": f"{rows} {cols} {L} {int(b) - 1} {m} {root}",
        }
        for name, text in variants.items():
            mp = t / f"m_{name}.txt"
            mp.write_text(text + "\n")
            self.assertIn(self.run_verify(mp, self.cert, "1", self.s, self.u), (None, self.truth), name)
        self.assertIsNone(self.run_verify(t / f"m_root.txt", self.cert, "1", self.s, self.u))

    def test_empty_and_garbage_certificates(self):
        bad = Path(self.tmp.name) / "bad.bin"
        rng = np.random.default_rng(8)
        cases = [b"", b"VCL2", b"VCL3" + self.cert.read_bytes()[4:], b"VCL2\x00" + varint(1 << 63)]
        cases += [b"VCL2" + bytes(rng.integers(0, 256, int(k), dtype=np.uint8)) for k in rng.integers(1, 400, 200)]
        for k, data in enumerate(cases):
            bad.write_bytes(data)
            self.assertIsNone(self.run_verify(self.man, bad, "1", self.s, self.u), k)
        print(f"\n[edge] {len(cases)} empty or random certificates rejected", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
