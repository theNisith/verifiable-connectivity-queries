"""What a day's certificate alone proves about its two cells, read from the stored certificates without any raster (post hoc).

  python tools/endpoint_bounds.py [output json]

The first and last corridor blocks contain the two cells, so the smallest value of the field that such a block allows is a
proven lower bound at its cell. The native verifier first accepts the certificate; only then are the two blocks read. A day
counts if both bounds are at or above the threshold (1, as in the plan) while the certified level is below it: then the
certificate proves that both places were warm and still not joined.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from verify_published_claim import CERTS, EXE, OFFSHORE, QUESTION, SHELF, cell


class Reader:
    def __init__(self, data):
        self.data, self.p = data, 0

    def take(self, n):
        assert self.p + n <= len(self.data)
        self.p += n
        return self.data[self.p - n:self.p]

    def var(self):
        out = shift = 0
        while True:
            byte = self.take(1)[0]
            out |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return out

    def ints(self, n):
        raw = self.take(2 * n)
        return [int.from_bytes(raw[2 * k:2 * k + 2], "little", signed=True) for k in range(n)]

    def block(self):  # level, row, and column of a block
        return self.take(1)[0], self.var(), self.var()


def endpoint_bounds(cert, weights, b, pair):
    """Lower bounds of the field in the first and the last corridor block, for a certificate that was accepted before."""
    m, k, rd = len(weights), 1 << b, Reader(cert)
    assert rd.take(4) == b"VCL2"
    rd.take(1), rd.var()  # kind and level
    lo = lambda mn, mx: sum(w * (x if w > 0 else y) for w, x, y in zip(weights, mn, mx))
    raw, summary = {}, {}
    for _ in range(rd.var()):
        i, j = rd.var(), rd.var()
        v = rd.ints(m * k * k)
        raw[i, j] = [v[z * k * k:(z + 1) * k * k] for z in range(m)]
    for _ in range(rd.var()):
        pos, s, _ = rd.block(), rd.ints(2 * m), rd.take(32)  # minimum and maximum of each layer, then a hash
        summary[pos] = lo(s[::2], s[1::2])
    corridor = [rd.block() for _ in range(rd.var())]
    out = []
    for (l, i, j), (r, c) in zip((corridor[0], corridor[-1]), (pair[:2], pair[2:])):
        assert (r >> l, c >> l) == (i, j)
        if l >= b and (l, i, j) in summary:
            out.append(summary[l, i, j])
            continue
        if l > b or (i >> (b - l), j >> (b - l)) not in raw:
            out.append(None)
            continue
        r0, c0, layers = (i << l) % k, (j << l) % k, raw[i >> (b - l), j >> (b - l)]
        part = [[v[x * k + y] for x in range(r0, r0 + (1 << l)) for y in range(c0, c0 + (1 << l))] for v in layers]
        out.append(lo([min(v) for v in part], [max(v) for v in part]))
    return out


def main(out):
    info = json.loads((CERTS.parent / "manifest_2014.json").read_text())
    grid, days = info["grid"], {}
    weights = [QUESTION.get(name, 0) for name in info["layers"]]
    pair = [int(x) for x in (*cell(grid, OFFSHORE), *cell(grid, SHELF))]
    with tempfile.TemporaryDirectory() as tmp:
        for day, root in sorted(info["days"].items()):
            man, cert = Path(tmp) / "manifest", CERTS / f"{day}_H1.cert"
            man.write_text(f"{grid['rows']} {grid['cols']} {info['padded_level']} {info['bucket_level']} {len(weights)} {root}\n")
            r = subprocess.run([EXE, "verify", str(man), str(cert), ",".join(map(str, weights)), *map(str, pair)], capture_output=True, text=True)
            verdict, _, level = r.stdout.strip().partition(" ")
            assert verdict == "ACCEPT", day
            low = endpoint_bounds(cert.read_bytes(), weights, info["bucket_level"], pair)
            days[day] = dict(level=int(level), offshore=low[0], shelf=low[1], bytes=cert.stat().st_size)
    cut = [d for d, v in days.items() if v["level"] < 1 and None not in low_pair(v) and min(low_pair(v)) >= 1]
    for d in cut:
        print(d, days[d])
    print(len(cut), "certificates alone prove two warm places that were not joined; first:", cut[0])
    print("block not opened directly:", sum(None in low_pair(v) for v in days.values()), "days")
    if out:
        Path(out).write_text(json.dumps(dict(unit="0.001 deg C", days=days), indent=1) + "\n", newline="\n")


def low_pair(v):
    return v["offshore"], v["shelf"]


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
