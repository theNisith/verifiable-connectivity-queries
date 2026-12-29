"""Check the outcome of the published-claim test from the stored certificates alone, without any raster.

  python tools/verify_published_claim.py [certificate dir]

The question is written with names and places: the field SST - P90 between 45 N, 142.5 W and 44.63 N, 124.37 W. The
trusted manifest (manifest_2014.json) gives the order of the layers, the units, the georeference and one root per day, so
the script takes nothing about the meaning of the data from the certificates. For every day from 1 June to 31 October
2014, the native verifier then accepts or rejects the certified level (H1 in the plan, E_1 in the paper). The decision rule of
preregistration/published_claim_2014.md is then applied to the accepted levels. Needs only Python and native/vcl_native
(or the program that the environment variable VCL_EXE names).
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
EXE = os.environ.get("VCL_EXE") or str(HERE / "native" / ("vcl_native.exe" if os.name == "nt" else "vcl_native"))
CERTS = HERE.parents[1] / "paper" / "query-time-connectivity" / "data" / "published_claim" / "certificates"
QUESTION = {"SST": 1, "P90": -1}
OFFSHORE, SHELF = (45.0, -142.5), (44.63, -124.37)  # latitude, longitude


def cell(grid, place):
    row, col = round((grid["first_row_lat"] - place[0]) / grid["step_deg"]), round((place[1] - grid["first_col_lon"]) / grid["step_deg"])
    assert 0 <= row < grid["rows"] and 0 <= col < grid["cols"], "place outside the map"
    return str(row), str(col)


def main(folder):
    info = json.loads((folder.parent / "manifest_2014.json").read_text())
    grid, joined = info["grid"], []
    assert set(QUESTION) <= set(info["layers"]), "unknown layer"
    field = ",".join(str(QUESTION.get(name, 0)) for name in info["layers"])
    calendar = [(date(2014, 6, 1) + timedelta(k)).strftime("%Y%m%d") for k in range(153)]
    missing = [d for d in calendar if d not in info["days"] or not (folder / f"{d}_H1.cert").is_file()]
    if missing or sorted(info["days"]) != calendar:  # the rule needs every day once, so a gap must not turn into an answer
        sys.exit(f"incomplete, no outcome: missing days {missing}, extra days {sorted(set(info['days']) - set(calendar))}")
    pair = (*cell(grid, OFFSHORE), *cell(grid, SHELF))
    with tempfile.TemporaryDirectory() as tmp:
        for day, root in sorted(info["days"].items()):
            man, cert = Path(tmp) / "manifest", folder / f"{day}_H1.cert"
            man.write_text(f"{grid['rows']} {grid['cols']} {info['padded_level']} {info['bucket_level']} {len(info['layers'])} {root}\n")
            r = subprocess.run([EXE, "verify", str(man), str(cert), field, *pair], capture_output=True, text=True)
            verdict, _, level = r.stdout.strip().partition(" ")
            if verdict != "ACCEPT":
                sys.exit(f"{cert.name}: {r.stdout.strip() or r.stderr.strip()}")
            joined.append((day, int(level) >= 1))
    print(f"{len(joined)} certificates accepted, {sum(f.stat().st_size for f in folder.glob('*_H1.cert')) / 1e6:.1f} MB")
    print("joined on", sum(j for d, j in joined if d < "20140914"), "of", sum(d < "20140914" for d, _ in joined), "days before 14 September,",
          sum(j for d, j in joined if d >= "20140914"), "of", sum(d >= "20140914" for d, _ in joined), "days from then on")
    runs = [d for k, (d, _) in enumerate(joined) if k and not joined[k - 1][1] and len(joined) - k >= 5 and all(j for _, j in joined[k:k + 5])]
    first = runs[0] if runs else None
    print("first run of at least five joined days starts on", first or "no day")
    print("rule (11 to 17 September):", "supported" if first and "20140911" <= first <= "20140917" else "not supported")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else CERTS)
