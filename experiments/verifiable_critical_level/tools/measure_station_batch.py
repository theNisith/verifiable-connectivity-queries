"""Added measurement: the 550 buoy certificates of the main map sent together instead of one by one.

  python tools/measure_station_batch.py <sst.i16> <p90.i16> <S_pairs.txt> <S_block.jsonl> <S_path.jsonl> <out.json> [processes=4]

Proves every pair again with the default search, checks level and size against the stored run, joins the certificates in
the order of the pair list, and compresses the result with standard LZMA (.xz). Nothing in the certificates changes: a
client unpacks them and checks each one as before. The two layers are compressed with the same codec for comparison. The sum of the proving times comes from the stored runs.
"""
import json
import lzma
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

EXE = Path(__file__).resolve().parent.parent / "native" / "vcl_native"


def main():
    sst, p90, pairs, block, path, out = sys.argv[1:7]
    q = [l.split() for l in open(pairs)]
    runs = [[json.loads(l) for l in open(f)][1:] for f in (block, path)]
    assert len(q) == len(runs[0]) == len(runs[1])
    with tempfile.TemporaryDirectory() as tmp:
        def one(i):
            c = Path(tmp) / f"{i}.bin"
            r = subprocess.run([str(EXE), "prove", "1799", "3600", "3", "block", "1,-1", *q[i], str(c) + ".m", str(c), sst, p90],
                               capture_output=True, text=True, check=True).stdout
            b = int(re.match(r"B (-?\d+) ", r)[1])
            data = c.read_bytes()
            assert b == runs[0][i]["B"] and len(data) == runs[0][i]["bytes"], i
            return data
        with ThreadPoolExecutor(int(sys.argv[7]) if len(sys.argv) > 7 else 4) as ex:
            certs = list(ex.map(one, range(len(q))))
    joined = b"".join(certs)
    res = dict(n=len(certs), bytes_one_by_one=len(joined), bytes_xz=len(lzma.compress(joined, preset=9)),
               bytes_layers_xz=sum(len(lzma.compress(Path(f).read_bytes(), preset=9)) for f in (sst, p90)),
               prove_s_default=round(sum(r["prove_ms"] for r in runs[0]) / 1e3, 1),
               prove_s_faster=round(sum(r["prove_ms"] for r in runs[1]) / 1e3, 1))
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(res)


if __name__ == "__main__":
    main()
