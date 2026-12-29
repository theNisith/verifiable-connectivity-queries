"""Pack the results of run_published_claim.py into the compact files of the paper's data folder.

  python tools/pack_published_claim.py <work dir> <out dir> <data dir>

Writes to <data dir>:
  queries.csv            one row per certificate: 918 of the main pair (timed one at a time) and 4,131 of the 27 pairs
  days.csv               one row per day: root, owner time, layer digests, and compressed layer sizes
  published_claim.json   the summary with the outcome of the decision rule
  certificates/          the 153 manifests and the 153 certificates of the main pair in field H1
Nothing is computed again. Rows of different steps are matched by day, field, and pair, and must agree.
"""
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_published_claim as pc


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(work, out, data):
    (data / "certificates").mkdir(parents=True, exist_ok=True)
    main_q, pair_q, sep, chk, siz = (pc.read(out / f"{n}.jsonl") for n in ("bench", "pairs", "separate", "check", "sizes"))
    key = lambda r, main_pair: (r["day"], r["field"], main_pair, *r["s"], *r["u"])
    checked = {key(r, r["main"]): r for r in chk}
    verdict = {(r["day"], r["field"]): r for r in sep}
    head = ["day", "field", "main", "s_row", "s_col", "u_row", "u_col", "B", "f_s", "f_u", "witness", "corridor", "ring", "raw", "sums", "sibs",
            "bytes", "prove_ms", "verify_ms", "verified", "separate_verifier", "labeling", "ordering", "ordering_bytes"]
    with open(data / "queries.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(head)
        for main_pair, rows in ((True, main_q), (False, pair_q)):
            for r in rows:
                c = checked.pop(key(r, main_pair))
                assert c["B"] == r["B"]
                v = verdict[r["day"], r["field"]] if main_pair else None
                assert not v or v["bytes"] == r["bytes"]
                w.writerow([r["day"], r["field"], int(main_pair), *r["s"], *r["u"], r["B"], c["fs"], c["fu"],
                            {0: "ring", 1: "endpoint", 2: "none"}[r["kind"]], r["corridor"], r["ring"], r["raw"], r["sums"], r["sibs"], r["bytes"],
                            r["prove_ms"], r["verify_ms"], int(r["ok"]), "" if not v else int(v["verdict"] == f"ACCEPT {r['B']}"),
                            int(c["labeling"]), int(c["ordering"]) if "ordering" in c else "", c.get("ordering_bytes", "")])
    assert not checked
    with open(data / "days.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        codecs = ("lz4", "zstd9_bitshuffle", "bbox_zlib")
        w.writerow(["day", "root", "owner_ms", "hash_bytes", "ordering_storage", "ordering_build_ms", *(f"sha256_{k}" for k in pc.ms.LAYERS),
                    *(f"{c}_{k}" for c in codecs for k in pc.ms.LAYERS)])
        for day, z in zip(pc.DAYS, siz):
            assert z["day"] == day
            q = [r for r in main_q if r["day"] == day]
            o = [r for r in chk if r["day"] == day and r["main"] and "ordering_storage" in r]
            root, = {r["root"] for r in q}
            stored, = {r["ordering_storage"] for r in o}
            mid = lambda v: sorted(v)[len(v) // 2]
            w.writerow([day, root, mid([r["owner_ms"] for r in q]), q[0]["hash_bytes"], stored, round(mid([r["ordering_build_ms"] for r in o]), 1),
                        *(sha(p) for p in pc.layers(work, day)), *(n for c in codecs for n in z[c])])
    shutil.copyfile(out / "published_claim.json", data / "published_claim.json")
    for day in pc.DAYS:
        for name in (f"{day}.manifest", f"{day}_H1.cert"):
            shutil.copyfile(out / "certificates" / name, data / "certificates" / name)
    print(sum(p.stat().st_size for p in data.rglob("*") if p.is_file()), "bytes in", data)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:4]))
