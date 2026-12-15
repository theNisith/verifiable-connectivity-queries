"""Oracle and tampering tests for the native C++ prover and verifier (native/vcl_native.cpp).

Run from experiments/verifiable_critical_level:  python -m unittest tests.test_native -v
The binary is built on first use with $CXX (default g++, then clang++).
"""

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from vcl.oracle import critical_level as oracle

HERE = Path(__file__).resolve().parent.parent
NATIVE = HERE / "native"
# VCL_EXE points the tests at a prebuilt binary (for example an MSVC or -DVCL_NO_INT128 build).
EXE = Path(os.environ["VCL_EXE"]) if os.environ.get("VCL_EXE") else NATIVE / ("vcl_native.exe" if os.name == "nt" else "vcl_native")
VOID = -32768


def build():
    src = NATIVE / "vcl_native.cpp"
    if os.environ.get("VCL_EXE"):
        return
    if EXE.exists() and EXE.stat().st_mtime >= max(src.stat().st_mtime, (NATIVE / "sha256.h").stat().st_mtime):
        return
    for cxx in [os.environ.get("CXX"), "g++", "clang++"]:
        if cxx and shutil.which(cxx):
            subprocess.run([cxx, "-O2", "-std=c++17", "-o", str(EXE), str(src)], check=True)
            return
    raise unittest.SkipTest("no C++ compiler (set CXX)")


def field(rng, rows, cols, void=0.0, spread=40):
    base = rng.integers(0, spread, size=(rows, cols))
    x = (base + np.roll(base, 1, 0) + np.roll(base, 1, 1) + np.roll(base, -1, 1)) // 4
    x = x.astype(np.int16)
    x[rng.random((rows, cols)) < void] = VOID
    return x


NEG = -(2 ** 31)


def write_layers(tmp, layers):
    paths = []
    for q, x in enumerate(layers):
        p = Path(tmp) / f"layer{q}.i16"
        x.astype("<i2").tofile(p)
        paths.append(str(p))
    return paths


def bench(tmp, x, b, cap, pairs, field="1", layers=None):
    layers = layers if layers is not None else [x]
    pf = Path(tmp) / "pairs.txt"
    pf.write_text("".join(f"{s[0]} {s[1]} {u[0]} {u[1]}\n" for s, u in pairs))
    rows, cols = layers[0].shape
    out = subprocess.run([str(EXE), "bench", str(rows), str(cols), str(b), str(cap), field, str(pf), *write_layers(tmp, layers)],
                         check=True, capture_output=True, text=True).stdout
    lines = [json.loads(l) for l in out.splitlines()]
    return lines[0], lines[1:]


def derived(layers, weights, c=0, mask=-1):
    """Reference evaluation of a query-time field: (values int64, valid mask)."""
    valid = np.ones(layers[0].shape, bool)
    f = np.full(layers[0].shape, c, np.int64)
    for k, x in enumerate(layers):
        if weights[k] != 0 or k == mask:
            valid &= x != VOID
        if k == mask:
            valid &= x > 0
        elif weights[k] != 0:
            f += weights[k] * x.astype(np.int64)
    return f, valid


def expected_level(x, s, u, valid=None):
    mask = (x != VOID) if valid is None else valid
    if not (mask[s] and mask[u]):
        return NEG
    e = oracle(x, mask, s, u)
    return NEG if e is None else e


class NativeOracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def test_matches_oracle_all_formats(self):
        rng = np.random.default_rng(20261215)
        checked = 0
        with tempfile.TemporaryDirectory() as tmp:
            for trial in range(40):
                rows, cols = int(rng.integers(3, 23)), int(rng.integers(3, 23))
                x = field(rng, rows, cols, void=float(rng.choice([0, 0.1, 0.3])))
                pairs = [((int(rng.integers(rows)), int(rng.integers(cols))), (int(rng.integers(rows)), int(rng.integers(cols))))
                         for _ in range(10)]
                for b in (0, 1, 2):
                    for cap in ("cell", "tile", "block"):
                        _, res = bench(tmp, x, b, cap, pairs)
                        for (s, u), r in zip(pairs, res):
                            self.assertNotIn("error", r, (trial, b, cap, s, u, r))
                            self.assertTrue(r["ok"], (trial, b, cap, s, u, r))
                            self.assertEqual(r["B"], expected_level(x, s, u), (trial, b, cap, s, u))
                            checked += 1
        print(f"\n[oracle] {checked} single-layer certificates", file=sys.stderr)
        self.assertGreaterEqual(checked, 3000)

    def test_ring_queries_on_smooth_field(self):
        # far-apart pairs on a smooth field exercise the parity ring (kind 0) rather than endpoint witnesses
        rng = np.random.default_rng(7)
        n = 48
        yy, xx = np.mgrid[0:n, 0:n]
        x = (1000 + 400 * np.sin(yy / 5.0) * np.cos(xx / 7.0) + rng.integers(0, 30, (n, n))).astype(np.int16)
        pairs = []
        while len(pairs) < 40:
            s = (int(rng.integers(n)), int(rng.integers(n))); u = (int(rng.integers(n)), int(rng.integers(n)))
            if abs(s[0] - u[0]) + abs(s[1] - u[1]) > n // 2:
                pairs.append((s, u))
        kinds = []
        with tempfile.TemporaryDirectory() as tmp:
            for b, cap in ((2, "block"), (2, "tile"), (0, "cell")):
                _, res = bench(tmp, x, b, cap, pairs)
                for (s, u), r in zip(pairs, res):
                    self.assertTrue(r["ok"], r)
                    self.assertEqual(r["B"], expected_level(x, s, u))
                    kinds.append(r["kind"])
        self.assertGreater(kinds.count(0), 10)


def varint(v):
    out = bytearray()
    while v >= 0x80:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v)
    return bytes(out)


def replace_B(data, newB):
    """Rewrite the header's zigzag-varint B (after 4-byte magic and 1-byte kind)."""
    p = 5
    while data[p] & 0x80:
        p += 1
    z = (newB << 1) ^ (newB >> 63)
    return data[:5] + varint(z & ((1 << 64) - 1)) + data[p + 1:]


class NativeDerivedFieldTests(unittest.TestCase):
    """Query-time fields over several layers, with interval-bound blocks."""

    @classmethod
    def setUpClass(cls):
        build()

    def test_derived_fields_match_oracle(self):
        rng = np.random.default_rng(31)
        checked = 0
        specs = [([1, -1], 0, -1, "1,-1;0;-1"), ([2, 1], -50, -1, "2,1;-50;-1"), ([1, -1, 0], 7, 2, "1,-1,0;7;2"),
                 ([0, -1, 0], 0, 2, "0,-1,0;0;2"),
                 # four layers with a mask, and weights near the supported range (|c| + 32768 sum|w| < 2^31)
                 ([3, -2, 1, 0], -100, 3, "3,-2,1,0;-100;3"), ([20000, -20000], 5, -1, "20000,-20000;5;-1")]
        with tempfile.TemporaryDirectory() as tmp:
            for trial in range(16):
                rows, cols = int(rng.integers(4, 21)), int(rng.integers(4, 21))
                a = field(rng, rows, cols, void=0.05)
                c = field(rng, rows, cols, void=0.05)
                m = (rng.random((rows, cols)) > 0.15).astype(np.int16)
                d = field(rng, rows, cols, void=0.05)
                pairs = [((int(rng.integers(rows)), int(rng.integers(cols))), (int(rng.integers(rows)), int(rng.integers(cols))))
                         for _ in range(8)]
                for weights, off, mask, spec in specs:
                    layers = [a, c, d, m] if len(weights) == 4 else [a, c, m][:len(weights)]
                    f, valid = derived(layers, weights, off, mask)
                    for b in (0, 1, 2):
                        for cap in ("cell", "block"):
                            _, res = bench(tmp, a, b, cap, pairs, spec, layers)
                            for (s, u), r in zip(pairs, res):
                                self.assertNotIn("error", r, (trial, spec, b, cap, s, u, r))
                                self.assertTrue(r["ok"], (trial, spec, b, cap, s, u, r))
                                self.assertEqual(r["B"], expected_level(f, s, u, valid), (trial, spec, b, cap, s, u))
                                checked += 1
        print(f"\n[derived] {checked} query-time-field certificates", file=sys.stderr)
        self.assertGreaterEqual(checked, 1500)

    def test_field_outside_supported_range_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = np.arange(16, dtype=np.int16).reshape(4, 4)
            pf = Path(tmp) / "p.txt"; pf.write_text("0 0 3 3\n")
            for spec, ok in (("65535", True), ("65536", False), ("30000,-35536", False), ("1;2147483000", False)):
                layers = write_layers(tmp, [a] * len(spec.split(";")[0].split(",")))
                r = subprocess.run([str(EXE), "bench", "4", "4", "1", "block", spec, str(pf), *layers], capture_output=True, text=True)
                self.assertEqual(r.returncode == 0, ok, (spec, r.stdout, r.stderr))

    def test_certificate_for_one_field_does_not_verify_another(self):
        rng = np.random.default_rng(5)
        n = 24
        yy, xx = np.mgrid[0:n, 0:n]
        a = (500 + 200 * np.sin(yy / 4.0) + rng.integers(0, 20, (n, n))).astype(np.int16)
        c = (300 + 150 * np.cos(xx / 3.0) + rng.integers(0, 20, (n, n))).astype(np.int16)
        with tempfile.TemporaryDirectory() as tmp:
            man, cert = Path(tmp) / "m.txt", Path(tmp) / "c.bin"
            s, u = (1, 1), (22, 21)
            subprocess.run([str(EXE), "prove", str(n), str(n), "2", "block", "1,-1",
                            str(s[0]), str(s[1]), str(u[0]), str(u[1]), str(man), str(cert), *write_layers(tmp, [a, c])],
                           check=True, capture_output=True)
            for spec, w in (("1,-1", [1, -1]), ("1,1", [1, 1]), ("-1,1", [-1, 1]), ("1,0", [1, 0])):
                r = subprocess.run([str(EXE), "verify", str(man), str(cert), spec, str(s[0]), str(s[1]), str(u[0]), str(u[1])],
                                   capture_output=True, text=True).stdout
                f, valid = derived([a, c], w)
                if r.startswith("ACCEPT"):
                    self.assertEqual(int(r.split()[1]), expected_level(f, s, u, valid), spec)
                else:
                    self.assertNotEqual(spec, "1,-1", r)


class NativeExhaustiveTinyTests(unittest.TestCase):
    """Falsification pass: every ordered pair on tiny grids, every threshold in the value lattice."""

    @classmethod
    def setUpClass(cls):
        build()

    def test_every_pair_every_threshold(self):
        from vcl.oracle import connected
        rng = np.random.default_rng(2026)
        pairs_checked = thresholds_checked = 0
        with tempfile.TemporaryDirectory() as tmp:
            for trial in range(12):
                rows, cols = int(rng.integers(2, 7)), int(rng.integers(2, 7))
                a = field(rng, rows, cols, void=0.1, spread=8)
                c = field(rng, rows, cols, void=0.1, spread=8)
                spec, w = (("1", [1]), ("1,-1", [1, -1]))[trial % 2]
                layers = [a] if len(w) == 1 else [a, c]
                f, valid = derived(layers, w)
                cells = [(r, q) for r in range(rows) for q in range(cols)]
                pairs = [(s, u) for s in cells for u in cells]
                lattice = sorted(set(f[valid].tolist())) or [0]
                for b, cap in ((0, "cell"), (1, "block"), (1, "tile")):
                    _, res = bench(tmp, a, b, cap, pairs, spec, layers)
                    for (s, u), r in zip(pairs, res):
                        self.assertTrue(r.get("ok"), (trial, b, cap, s, u, r))
                        B = r["B"]
                        for t in [lattice[0] - 1] + lattice + [lattice[-1] + 1]:
                            self.assertEqual(connected(f, valid, s, u, t), B != NEG and t <= B, (trial, s, u, t, B))
                            thresholds_checked += 1
                        pairs_checked += 1
        print(f"\n[exhaustive] {pairs_checked} pair certificates, {thresholds_checked} threshold checks", file=sys.stderr)
        self.assertGreater(pairs_checked, 1000)


class NativeTamperTests(unittest.TestCase):
    """A tampered certificate must never be accepted with a wrong answer."""

    @classmethod
    def setUpClass(cls):
        build()

    def _prove(self, tmp, x, b, cap, s, u):
        man, cert = Path(tmp) / "m.txt", Path(tmp) / "c.bin"
        subprocess.run([str(EXE), "prove", str(x.shape[0]), str(x.shape[1]), str(b), cap, "1",
                        str(s[0]), str(s[1]), str(u[0]), str(u[1]), str(man), str(cert), *write_layers(tmp, [x])],
                       check=True, capture_output=True)
        return man, cert

    def _verify(self, man, cert_path, s, u, field="1"):
        r = subprocess.run([str(EXE), "verify", str(man), str(cert_path), field, str(s[0]), str(s[1]), str(u[0]), str(u[1])],
                           capture_output=True, text=True)
        out = r.stdout.strip()
        return int(out.split()[1]) if out.startswith("ACCEPT") else None

    def test_byte_flips_never_change_the_answer(self):
        rng = np.random.default_rng(99)
        random.seed(99)
        n = 32
        yy, xx = np.mgrid[0:n, 0:n]
        x = (1000 + 300 * np.sin(yy / 4.0) * np.cos(xx / 5.0) + rng.integers(0, 20, (n, n))).astype(np.int16)
        flips = rejected = 0
        with tempfile.TemporaryDirectory() as tmp:
            for (s, u) in (((1, 1), (30, 29)), ((3, 28), (29, 2)), ((15, 0), (16, 31))):
                truth = expected_level(x, s, u)
                for b, cap in ((2, "block"), (1, "tile")):
                    man, cert = self._prove(tmp, x, b, cap, s, u)
                    self.assertEqual(self._verify(man, cert, s, u), truth)
                    data = cert.read_bytes()
                    positions = random.sample(range(len(data)), min(120, len(data)))
                    for p in positions:
                        bad = bytearray(data)
                        bad[p] ^= 1 << random.randrange(8)
                        tp = Path(tmp) / "bad.bin"
                        tp.write_bytes(bytes(bad))
                        got = self._verify(man, tp, s, u)
                        flips += 1
                        if got is None:
                            rejected += 1
                        else:
                            self.assertEqual(got, truth, (s, u, b, cap, p))
                    # semantic mutations: claim B - 1 and B + 1 with the same evidence
                    for delta in (-1, 1):
                        bad = replace_B(data, truth + delta)
                        tp = Path(tmp) / "bad.bin"
                        tp.write_bytes(bytes(bad))
                        self.assertIsNone(self._verify(man, tp, s, u), (s, u, b, cap, delta))
                    # wrong query: the same certificate must not verify for another pair
                    s2 = (s[0], (s[1] + 7) % n)
                    self.assertIn(self._verify(man, cert, s2, u), (None, expected_level(x, s2, u)))
        print(f"\n[tamper] {flips} byte flips, {rejected} rejected, 0 wrong answers", file=sys.stderr)
        self.assertGreater(rejected / flips, 0.9)

    def test_malformed_input_is_rejected_cleanly(self):
        """Truncations and oversized counts end in a REJECT line, never a crash or a large allocation."""
        n = 16
        yy, xx = np.mgrid[0:n, 0:n]
        x = (500 + 200 * np.sin(yy / 3.0) * np.cos(xx / 4.0)).astype(np.int16)
        s, u = (1, 1), (14, 13)
        with tempfile.TemporaryDirectory() as tmp:
            man, cert = self._prove(tmp, x, 2, "block", s, u)
            data = cert.read_bytes()
            head = data[:5] + varint(0)  # magic, kind, B = 0
            huge = varint((1 << 62) + 5)
            zero = varint(0)
            cases = [data[:k] for k in range(0, len(data), max(1, len(data) // 60))]
            cases += [head + huge,                       # buckets
                      head + zero + huge,                # summaries
                      head + zero * 2 + huge,            # corridor
                      head + zero * 3 + huge,            # ring
                      head + zero * 4 + huge,            # sibling hashes
                      head + b"\xff" * 12]               # varint longer than 64 bits
            tp = Path(tmp) / "bad.bin"
            for k, bad in enumerate(cases):
                tp.write_bytes(bytes(bad))
                r = subprocess.run([str(EXE), "verify", str(man), str(tp), "1", str(s[0]), str(s[1]), str(u[0]), str(u[1])],
                                   capture_output=True, text=True, timeout=10)
                self.assertEqual(r.returncode, 3, (k, r.stdout, r.stderr))
                self.assertTrue(r.stdout.startswith("REJECT"), (k, r.stdout))
            print(f"\n[malformed] {len(cases)} malformed certificates rejected cleanly", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()


class TestOrderingBaselineProofs(unittest.TestCase):
    """The precomputed-ordering baseline serializes its proofs; its own verifier and the independent Python
    checker must accept them, agree with the oracle, and reject a one-byte change."""

    def test_serialized_ordering_proofs_verify(self):
        cxx = next((c for c in [os.environ.get("CXX"), "g++", "clang++"] if c and shutil.which(c)), None)
        if cxx is None:
            raise unittest.SkipTest("no C++ compiler (set CXX)")
        rng = np.random.default_rng(7)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "krt_baseline"
            subprocess.run([cxx, "-O2", "-std=c++17", "-o", str(exe), str(NATIVE / "krt_baseline.cpp")], check=True)
            rows, cols = 37, 53
            x = field(rng, rows, cols, spread=30)
            fp = Path(tmp) / "f.i16"
            x.astype("<i2").tofile(fp)
            pairs = []
            while len(pairs) < 60:
                s, u = (int(rng.integers(rows)), int(rng.integers(cols))), (int(rng.integers(rows)), int(rng.integers(cols)))
                if s != u:
                    pairs.append((*s, *u))
            pf = Path(tmp) / "pairs.txt"
            pf.write_text("".join(f"{a} {b} {c} {d}\n" for a, b, c, d in pairs))
            dump = Path(tmp) / "dump"
            dump.mkdir()
            out = subprocess.run([str(exe), str(rows), str(cols), "2", str(pf), str(fp)], check=True, capture_output=True,
                                 text=True, env={**os.environ, "KRT_DUMP": str(dump)}).stdout
            lines = [json.loads(l) for l in out.splitlines()]
            (Path(tmp) / "out.jsonl").write_text(out)
            for row, (a, b, c, d) in zip(lines[1:], pairs):
                self.assertTrue(row["verified"])
                self.assertEqual(row["serialized"], row["bytes"])
                self.assertEqual(row["B"], oracle(x, np.ones(x.shape, bool), (a, b), (c, d)))
            r = subprocess.run([sys.executable, str(HERE / "tools" / "verify_krt_proofs.py"), str(Path(tmp) / "out.jsonl"),
                                str(pf), str(dump)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
