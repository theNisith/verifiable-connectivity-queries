"""Adversarial synthetic grids: where block certificates lose their advantage.

  python tools/run_worstcase.py <out.json> [sizes...]

Families (n x n cells, one layer, field "1"):
  serpentine  a one-cell-wide winding channel of high cells through a low background; s and u at its ends,
              so any corridor follows the whole channel (about n^2/4 cells).
  noise       i.i.d. uniform values: level sets are fragmented and blocks shrink to single cells.
  moat        a high plateau cut by a one-cell-wide low circular moat of radius n/3 around s; u outside,
              so the separation ring must follow the whole moat.
  masked      smooth terrain-like field with a random mask with 35% voids committed as a second layer (field "1,0;0;1").
For each, a few query pairs are certified (bucket level 3, block format), and certificate bytes, prove and
verify time, and the prover's peak resident memory (from a separate process) are recorded.
"""
import json, resource, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent.parent
EXE = HERE / "native" / ("vcl_native.exe" if sys.platform == "win32" else "vcl_native")


def serpentine(n, rng):
    x = np.full((n, n), 100, np.int16)
    for r in range(1, n - 1, 2):
        x[r, 1:n - 1] = 1000
    for k, r in enumerate(range(1, n - 3, 2)):
        x[r + 1, (n - 2) if k % 2 == 0 else 1] = 1000
    last = max(r for r in range(1, n - 1, 2))
    k_last = len(range(1, n - 3, 2))
    end_col = 1 if k_last % 2 == 1 else n - 2
    return x, [((1, 1), (last, end_col))]


def noise(n, rng):
    x = rng.integers(0, 1000, (n, n)).astype(np.int16)
    pairs = []
    while len(pairs) < 5:
        s, u = tuple(rng.integers(0, n, 2)), tuple(rng.integers(0, n, 2))
        if abs(s[0] - u[0]) + abs(s[1] - u[1]) >= n // 3:
            pairs.append((tuple(map(int, s)), tuple(map(int, u))))
    return x, pairs


def moat(n, rng):
    yy, xx = np.mgrid[0:n, 0:n]
    c = n // 2
    d = np.sqrt((yy - c) ** 2 + (xx - c) ** 2)
    x = (900 + rng.integers(0, 50, (n, n))).astype(np.int16)
    x[np.abs(d - n / 3) < 0.75] = 100
    return x, [((c, c), (2, 2)), ((c, c + 3), (n - 3, n - 3))]


def masked(n, rng):
    yy, xx = np.mgrid[0:n, 0:n]
    base = (500 + 300 * np.sin(yy / (n / 9)) * np.cos(xx / (n / 7)) + rng.integers(0, 30, (n, n))).astype(np.int16)
    mask = (rng.random((n, n)) > 0.35).astype(np.int16)  # 35% random voids, above the 4-connected percolation threshold
    mask[0, :] = mask[-1, :] = 1
    idx = np.argwhere(mask > 0)
    pairs = []
    while len(pairs) < 5:
        s, u = idx[rng.integers(len(idx))], idx[rng.integers(len(idx))]
        if abs(int(s[0]) - int(u[0])) + abs(int(s[1]) - int(u[1])) >= n // 3:
            pairs.append(((int(s[0]), int(s[1])), (int(u[0]), int(u[1]))))
    return (base, mask), pairs


PEAK = r'''
import resource, subprocess, sys, json
r = subprocess.run(sys.argv[1:], capture_output=True, text=True, check=True)
print(json.dumps({"out": r.stdout, "maxrss_kb": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss}))
'''


def main():
    out = sys.argv[1]
    sizes = [int(v) for v in sys.argv[2:]] or [256, 512, 1024]
    rng = np.random.default_rng(7)
    res = []
    with tempfile.TemporaryDirectory() as tmp:
        for fam, gen in (("serpentine", serpentine), ("noise", noise), ("moat", moat), ("masked", masked)):
            for n in sizes:
                data, pairs = gen(n, rng)
                layers = list(data) if isinstance(data, tuple) else [data]
                paths = []
                for q, x in enumerate(layers):
                    p = Path(tmp) / f"{fam}_{n}_{q}.i16"; x.astype("<i2").tofile(p); paths.append(str(p))
                pf = Path(tmp) / f"{fam}_{n}.pairs.txt"
                pf.write_text("".join(f"{s[0]} {s[1]} {u[0]} {u[1]}\n" for s, u in pairs))
                spec = "1,0;0;1" if fam == "masked" else "1"
                r = subprocess.run([sys.executable, "-c", PEAK, str(EXE), "bench", str(n), str(n), "3", "block", spec, str(pf), *paths],
                                   capture_output=True, text=True, check=True)
                j = json.loads(r.stdout)
                lines = [json.loads(l) for l in j["out"].splitlines()]
                for d in lines[1:]:
                    res.append(dict(family=fam, n=n, kind=d["kind"], corridor=d["corridor"], ring=d["ring"], bytes=d["bytes"],
                                    prove_ms=d["prove_ms"], verify_ms=d["verify_ms"], ok=d["ok"], peak_mb=j["maxrss_kb"] / 1024,
                                    raster_mb=n * n * 2 * len(layers) / 1e6))
                    print(fam, n, {k: res[-1][k] for k in ("kind", "corridor", "ring", "bytes", "prove_ms", "verify_ms", "ok", "peak_mb")}, flush=True)
    Path(out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
