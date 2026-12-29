"""Deliberate forgeries against the native C++ verifier (native/forgeries.cpp), and real certificates of the Oregon test
shown for the wrong day.

Run from experiments/verifiable_critical_level:  python -m unittest tests.test_native_forgeries -v
"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_native import replace_B

HERE = Path(__file__).resolve().parents[1]
CERTS = HERE.parents[1] / "paper" / "query-time-connectivity" / "data" / "published_claim" / "certificates"
TRIALS = os.environ.get("VCL_FORGERY_TRIALS", "300")


def compile_to(tmp, name):
    exe = Path(tmp) / name
    subprocess.run([os.environ.get("CXX", "g++"), "-O2", "-std=c++17", "-o", str(exe), str(HERE / "native" / f"{name}.cpp")], check=True)
    return exe


class ForgeryTests(unittest.TestCase):
    def test_no_forgery_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([str(compile_to(tmp, "forgeries")), TRIALS, "1"], capture_output=True, text=True)
        print("\n" + r.stdout, file=sys.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout.splitlines()[-1])["false_accepted"], 0)

    def test_real_certificates_of_another_day_or_level(self):
        """The 153 certificates of the Oregon test: accepted for their own day, refused for the next day's root and for B +- 1."""
        info = json.loads((CERTS.parent / "manifest_2014.json").read_text())
        g, days = info["grid"], sorted(info["days"])
        field = ",".join(str({"SST": 1, "P90": -1}.get(name, 0)) for name in info["layers"])
        with tempfile.TemporaryDirectory() as tmp:
            exe = compile_to(tmp, "vcl_native")

            def ask(cert, root):
                man = Path(tmp) / "m"
                man.write_text(f"{g['rows']} {g['cols']} {info['padded_level']} {info['bucket_level']} {len(info['layers'])} {root}\n")
                return subprocess.run([str(exe), "verify", str(man), str(cert), field, "892", "149", "929", "1962"],
                                      capture_output=True, text=True).stdout.split(maxsplit=1)

            for k, day in enumerate(days):
                cert, bad = CERTS / f"{day}_H1.cert", Path(tmp) / "bad.cert"
                verdict, level = ask(cert, info["days"][day])
                self.assertEqual(verdict, "ACCEPT")
                self.assertEqual(ask(cert, info["days"][days[(k + 1) % len(days)]]), ["REJECT", "root mismatch\n"])
                for delta in (-1, 1):
                    bad.write_bytes(replace_B(cert.read_bytes(), int(level) + delta))
                    self.assertEqual(ask(bad, info["days"][day])[0], "REJECT")

    def test_second_verifier(self):
        """tools/independent_verifier.py accepts the 153 certificates at the same levels and agrees on forged ones."""
        sys.path.insert(0, str(HERE / "tools"))
        import forge_native
        import independent_verifier as iv
        info = json.loads((CERTS.parent / "manifest_2014.json").read_text())
        g, weights = info["grid"], {"SST": 1, "P90": -1}
        field = ",".join(str(weights.get(name, 0)) for name in info["layers"])
        with open(CERTS.parent / "queries.csv", newline="") as f:
            level = {r["day"]: int(r["B"]) for r in csv.DictReader(f) if r["field"] == "H1" and r["main"] == "1"}
        for day, root in info["days"].items():
            man = (g["rows"], g["cols"], info["padded_level"], info["bucket_level"], len(info["layers"]), bytes.fromhex(root))
            self.assertEqual(iv.verify(man, (CERTS / f"{day}_H1.cert").read_bytes(), field, (892, 149), (929, 1962)), level[day])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(forge_native.main(str(compile_to(tmp, "vcl_native")), 5, 4), 0)


if __name__ == "__main__":
    unittest.main()
