"""Exhaustive-oracle and mutation tests for the verifiable critical-level prototype."""

import copy
import random
import unittest

import numpy as np

from vcl.archive import Archive
from vcl.certificate import Checker, Reject, certify
from vcl.oracle import critical_level as oracle

MODES = [("first", "component"), ("tile", "component"), ("first", "mincut"), ("tile", "mincut")]


def field(rng, rows, cols, masked=0.15, spread=12):
    base = rng.integers(0, spread, size=(rows, cols))
    smooth = (base + np.roll(base, 1, 0) + np.roll(base, 1, 1)) // 3
    mask = rng.random((rows, cols)) >= masked
    return smooth.astype(np.int16), mask


class ExhaustiveTests(unittest.TestCase):
    def test_all_modes_match_oracle(self):
        rng = np.random.default_rng(20261215)
        checked = 0
        for trial in range(60):
            rows, cols = int(rng.integers(3, 14)), int(rng.integers(3, 14))
            side = int(rng.choice([2, 3, 4, 5]))
            values, mask = field(rng, rows, cols, masked=float(rng.choice([0, 0.1, 0.3])))
            archive = Archive(values, mask, side)
            checker = Checker(archive.root, values.shape, side)
            for _ in range(12):
                s = (int(rng.integers(rows)), int(rng.integers(cols)))
                u = (int(rng.integers(rows)), int(rng.integers(cols)))
                expected = oracle(values, mask, s, u) if mask[s] and mask[u] else None
                for path_mode, barrier_mode in MODES:
                    cert = certify(archive, s, u, path_mode, barrier_mode)
                    self.assertEqual(checker.check(cert), expected, (trial, s, u, path_mode, barrier_mode))
                    checked += 1
        self.assertGreater(checked, 2500)

    def test_grid_edge_and_corner_barriers(self):
        values = np.array([[9, 1, 9], [1, 1, 1], [9, 1, 9]], dtype=np.int16)
        archive = Archive(values, np.ones_like(values, bool), 2)
        checker = Checker(archive.root, values.shape, 2)
        for mode in MODES:
            self.assertEqual(checker.check(certify(archive, (0, 0), (2, 2), *mode)), 1)
        mask = np.ones_like(values, bool)
        mask[1, :] = False
        archive = Archive(values, mask, 2)
        checker = Checker(archive.root, values.shape, 2)
        self.assertIsNone(checker.check(certify(archive, (0, 0), (2, 2))))


class MutationTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.values, self.mask = field(rng, 16, 16, masked=0.1, spread=20)
        self.archive = Archive(self.values, self.mask, 4)
        self.checker = Checker(self.archive.root, self.values.shape, 4)
        self.certs = []
        for _ in range(40):
            s = (int(rng.integers(16)), int(rng.integers(16)))
            u = (int(rng.integers(16)), int(rng.integers(16)))
            if self.mask[s] and self.mask[u] and s != u:
                self.certs.append(certify(self.archive, s, u))

    def rejects(self, cert):
        with self.assertRaises(Reject):
            self.checker.check(cert)

    def test_wrong_level(self):
        for cert in self.certs:
            if cert.B is None:
                continue
            for delta in (-1, 1):
                bad = copy.deepcopy(cert)
                bad.B += delta
                self.rejects(bad)

    def test_forged_leaf_bounds(self):
        for cert in self.certs:
            bad = copy.deepcopy(cert)
            t, ev = next(iter(bad.evidence.items()))
            ev.leaf = type(ev.leaf)(ev.leaf.index, ev.leaf.minimum - 1, ev.leaf.maximum,
                                    ev.leaf.valid_count, ev.leaf.mask_hash, ev.leaf.payload_hash)
            self.rejects(bad)

    def test_foreign_root(self):
        other = Archive(self.values + 1, self.mask, 4)
        checker = Checker(other.root, self.values.shape, 4)
        for cert in self.certs:
            with self.assertRaises(Reject):
                checker.check(cert)

    def test_tampered_payload(self):
        for cert in self.certs:
            bad = copy.deepcopy(cert)
            for ev in bad.evidence.values():
                if ev.payload is not None:
                    ev.payload = ev.payload[:-1] + bytes([ev.payload[-1] ^ 1])
                    self.rejects(bad)
                    break

    def test_barrier_edge_removed_or_retagged(self):
        tested = 0
        for cert in self.certs:
            if not cert.barrier:
                continue
            bad = copy.deepcopy(cert)
            bad.barrier.pop(len(bad.barrier) // 2)
            self.rejects(bad)  # odd degree somewhere
            tested += 1
        self.assertGreater(tested, 3)

    def test_missing_evidence(self):
        for cert in self.certs:
            bad = copy.deepcopy(cert)
            bad.evidence.pop(next(iter(bad.evidence)))
            self.rejects(bad)

    def test_path_through_low_cell(self):
        for cert in self.certs:
            if cert.B is None or len(cert.path) < 3:
                continue
            bad = copy.deepcopy(cert)
            bad.B = max(self.values[r, c] for r, c in bad.path if self.mask[r, c]) + 1
            self.rejects(bad)


if __name__ == "__main__":
    unittest.main()
