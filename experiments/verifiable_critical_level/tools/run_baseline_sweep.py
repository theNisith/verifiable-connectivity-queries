"""Certify a sweep of baseline mixtures from one commitment (the baseline-choice application).

Layers (tools/data/oisst_baselines.py): SST, P_fixed, P_trailing, in 0.01 degC. For j = 0..16 the field is
  F_j = 16 SST - (16 - j) P_fixed - j P_trailing      (units 1/1600 degC; t = j/16 is the trailing weight)
and two cells are connected through warm water at t when B(F_j) >= 1 (strictly above the baseline).

Pairs: the worked pair (given on the command line, selected after inspection, reported separately) and
<n> random pairs of distinct cells, seed <seed>, both active under both baselines, connected under the
fixed baseline, at least 85 cells apart (L1). For every pair and every j we run
  - our certificate over the three committed layers (bucket level 3, block format), verified;
  - the owner-precomputed ordering of F_j (krt_baseline, q = 4), whose level must agree;
  - an independent check: scipy 4-neighbour labelling of {F_j >= B} joins the pair and {F_j >= B+1} does not.

    python run_baseline_sweep.py <layers dir> <out.json> <n> <seed> <sr> <sc> <ur> <uc>
"""
import json, subprocess, sys, tempfile, zlib
from pathlib import Path
import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent.parent
EXE = HERE / "native" / ("vcl_native.exe" if sys.platform == "win32" else "vcl_native")
KRT = HERE / "native" / ("krt_baseline.exe" if sys.platform == "win32" else "krt_baseline")
VOID = -32768
N = 256
NAMES = ("sst_20240315", "p90_fixed", "p90_trailing")


def run(cmd):
    return [json.loads(l) for l in subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()]


def main(d, out, n, seed, *worked):
    d = Path(d)
    paths = [d / f"{nm}.i16" for nm in NAMES]
    sst, p0, p1 = (np.fromfile(p, "<i2").reshape(N, N).astype(np.int64) for p in paths)
    valid = sst != VOID
    a0, a1 = valid & (sst > p0), valid & (sst > p1)
    l0, _ = ndimage.label(a0)
    common = np.argwhere(a0 & a1)
    rng = np.random.default_rng(int(seed))
    pairs = []
    while len(pairs) < int(n):
        s, u = common[rng.integers(len(common))], common[rng.integers(len(common))]
        if abs(int(s[0]) - int(u[0])) + abs(int(s[1]) - int(u[1])) >= 85 and l0[tuple(s)] == l0[tuple(u)]:
            pairs.append((tuple(int(v) for v in s), tuple(int(v) for v in u)))
    wk = tuple(int(v) for v in worked)
    pairs.append(((wk[0], wk[1]), (wk[2], wk[3])))
    raw = b"".join(p.read_bytes() for p in paths)
    res = dict(pairs=[list(map(list, p)) for p in pairs], worked_index=len(pairs) - 1,
               download_raw=len(raw), download_zlib9=len(zlib.compress(raw, 9)), fields={})
    with tempfile.TemporaryDirectory() as tmp:
        pf = Path(tmp) / "pairs.txt"
        pf.write_text("".join(f"{s[0]} {s[1]} {u[0]} {u[1]}\n" for s, u in pairs))
        for j in range(17):
            spec = f"16,{-(16 - j)},{-j}"
            f = 16 * sst - (16 - j) * p0 - j * p1
            fv = np.where(valid, f, VOID)
            assert fv[valid].min() > VOID and fv.max() <= 32767
            ex = Path(tmp) / "f.i16"
            fv.astype("<i2").tofile(ex)
            ad = run([str(EXE), "bench", str(N), str(N), "3", "block", spec, str(pf), *map(str, paths)])
            kr = run([str(KRT), str(N), str(N), "4", str(pf), str(ex)])
            q = []
            for (s, u), a, k in zip(pairs, ad[1:], kr[1:]):
                B = a["B"]
                assert a["ok"] and k["verified"] and k["B"] == B, (j, s, u, a, k)
                lab, _ = ndimage.label(valid & (f >= B))
                lab2, _ = ndimage.label(valid & (f >= B + 1))
                assert lab[s] > 0 and lab[s] == lab[u] and not (lab2[s] > 0 and lab2[s] == lab2[u]), (j, s, u, B)
                q.append(dict(B=B, kind=a["kind"], bytes=a["bytes"], prove=a["prove_ms"], verify=a["verify_ms"], krt=k["bytes"]))
            res["fields"][j] = dict(spec=spec, queries=q, owner_ms=ad[0]["tree_ms"] + ad[0]["pyramid_ms"],
                                    hash_bytes=ad[0]["hash_bytes"], krt_storage=kr[0].get("storage_bytes"))
            print(j, "ok", flush=True)
    Path(out).write_text(json.dumps(res) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
