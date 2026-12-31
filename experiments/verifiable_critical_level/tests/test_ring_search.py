"""The planar ring search (native/ring_planar.h, Corollary 2) against the earlier searches of the native prover.

Run from experiments/verifiable_critical_level:  python -m unittest tests.test_ring_search -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
RINGS = os.environ.get("VCL_RING_TRIALS", "4000")


class RingSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.exe = str(Path(cls.tmp.name) / "ring_search")
        subprocess.run([os.environ.get("CXX", "g++"), "-O2", "-std=c++17", "-o", cls.exe, str(HERE / "native" / "ring_search.cpp")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_json(self, *args):
        r = subprocess.run([self.exe, *map(str, args)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def test_same_ring_length_on_random_grids(self):
        d = self.run_json("random", 11, RINGS)
        print(f"\n[rings] {d['rings']} ring queries, {d['certificates']} certificates, {d['handed_over']} handed over", file=sys.stderr)
        self.assertEqual(d["rings"], int(RINGS))
        self.assertGreater(min(d["split"], d["through_exterior"], d["handed_over"]), 0)
        self.assertLessEqual(d["max_level_over_nodes"], 4)   # the bound in the proof of Section S10

    def test_same_ring_length_on_hard_grids(self):
        for family in ("checker", "winding", "nested"):
            res = {m: self.run_json("hard", family, 64, m) for m in ("default", "path", "handover", "planar")}
            self.assertEqual(len({d["ring"] for d in res.values()}), 1, family)
            if family != "nested":   # there, the search of Corollary 1 stays below its budget
                self.assertTrue(res["handover"]["handed_over"], family)


if __name__ == "__main__":
    unittest.main()
