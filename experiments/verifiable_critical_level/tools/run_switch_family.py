"""Switch family: summaries that agree, difference answers that do not, and one commitment serving both.

Construction (Proposition 2 of the article), n a power of two, n >= 8, zero-based (row, column):
  P   serpentine path along rows 0, 4, ..., n-4, joined alternately through the three cells of the last
      and the first column; s = (0, 0), t = (n-4, 0).
  bits one per p = (r, c), q = (r+1, c+1), r in {0, 4, ..., n-4}, c in {2, 4, ..., n-4}; k = n^2/8 - n/2.
  D   2 on P and on every q, 0 elsewhere.
  A   2 on even-parity cells, 1 on odd; (A(p), A(q)) = (2+z, 3-z); finally A(s) = D(s) = 0.

Checks, all independent of the prover:
  1. every world has the same joint (D, A) histogram in each aligned 2x2 square (hence every larger one);
  2. every world has the same edge minima, hence the same distinct-terminal critical levels, for many
     coordinatewise nondecreasing projections g(D, A) (all a*D + c*A with a, c in 0..4, and random monotone tables);
  3. thresholded BFS on D - A recovers every bit from the two path neighbours of p (level 0 or -1),
     and B(s, t) = 0 iff all bits are 0;
  4. the owner-precomputed ordering of each layer (krt_baseline, q = 4) has the same position and gap
     roots in every world, i.e. the per-layer orderings are byte-identical;
  5. native prover/verifier on the intact grid: the same commitment proves B(s, t) = 0 for D + A and for D - A;
     records raw buckets opened, corridor length and serialized bytes. With b >= 3 the difference must open
     every bucket and the corridor must list every path cell.

Usage: python run_switch_family.py <out.csv>   (needs native/vcl_native built)
"""
import csv, json, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

NATIVE = Path(__file__).resolve().parents[1] / "native"
EXE = NATIVE / ("vcl_native.exe" if os.name == "nt" else "vcl_native")
KRT = NATIVE / ("krt_baseline.exe" if os.name == "nt" else "krt_baseline")


def path_mask(n):
    P = np.zeros((n, n), bool)
    for r in range(0, n - 3, 4):
        P[r, :] = True
        if r + 4 <= n - 4:
            col = n - 1 if (r // 4) % 2 == 0 else 0
            P[r + 1:r + 4, col] = True
    return P


def switches(n):
    return [((r, c), (r + 1, c + 1)) for r in range(0, n - 3, 4) for c in range(2, n - 3, 2)]


def world(n, bits):
    """bits: array of 0/1, one per switch."""
    P = path_mask(n)
    yy, xx = np.mgrid[0:n, 0:n]
    A = np.where((yy + xx) % 2 == 0, 2, 1).astype(np.int64)
    D = np.where(P, 2, 0).astype(np.int64)
    for z, (p, q) in zip(bits, switches(n)):
        A[p], A[q] = 2 + z, 3 - z
        D[q] = 2
    A[0, 0] = D[0, 0] = 0
    return D, A


def edge_minima(g):
    return np.concatenate([np.minimum(g[:, :-1], g[:, 1:]).ravel(), np.minimum(g[:-1, :], g[1:, :]).ravel()])


def histograms(D, A):
    n = D.shape[0]
    code = D * 4 + A  # values 0..3 each
    blocks = code.reshape(n // 2, 2, n // 2, 2).transpose(0, 2, 1, 3).reshape(n // 2, n // 2, 4)
    return np.sort(blocks, axis=2)


def labels(x, t):
    """4-connected component labels of {x >= t}; -1 for inactive cells."""
    n = x.shape[0]
    lab = -np.ones(x.shape, np.int64)
    act = x >= t
    cur = 0
    for r0 in range(n):
        for c0 in range(n):
            if act[r0, c0] and lab[r0, c0] < 0:
                stack = [(r0, c0)]
                lab[r0, c0] = cur
                while stack:
                    r, c = stack.pop()
                    for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                        if 0 <= rr < n and 0 <= cc < n and act[rr, cc] and lab[rr, cc] < 0:
                            lab[rr, cc] = cur
                            stack.append((rr, cc))
                cur += 1
    return lab


def level(labs, a, b):
    """Largest of the thresholds (1, 0, -1) at which a and b are connected (labs ordered by threshold)."""
    for t in (1, 0, -1):
        L = labs[t]
        if L[a] >= 0 and L[a] == L[b]:
            return t
    return None


def check_python(n, worlds, rng):
    k = len(switches(n))
    D0, A0 = world(n, np.zeros(k, int))
    H0 = histograms(D0, A0)
    projections = [(a, c) for a in range(5) for c in range(5)]
    tables = [np.maximum.accumulate(np.maximum.accumulate(rng.integers(0, 50, (4, 4)), axis=0), axis=1) for _ in range(10)]
    base = [edge_minima(a * D0 + c * A0) for a, c in projections] + [edge_minima(T[D0, A0]) for T in tables]
    answers = 0
    for bits in worlds:
        D, A = world(n, bits)
        assert set(np.unique(D)) <= {0, 2} and set(np.unique(A)) <= {0, 1, 2, 3}
        assert np.array_equal(histograms(D, A), H0)
        now = [edge_minima(a * D + c * A) for a, c in projections] + [edge_minima(T[D, A]) for T in tables]
        assert all(np.array_equal(x, y) for x, y in zip(now, base))
        x = D - A
        labs = {t: labels(x, t) for t in (1, 0, -1)}
        assert level(labs, (0, 0), (n - 4, 0)) == (0 if not bits.any() else -1)
        for z, (p, q) in zip(bits, switches(n)):
            assert level(labs, (p[0], p[1] - 1), (p[0], p[1] + 1)) == -z
        answers += 1 + k
    return answers


def native(n, b, field, tmp, D, A):
    d, a = Path(tmp) / "d.i16", Path(tmp) / "a.i16"
    d.write_bytes(D.astype("<i2").tobytes())
    a.write_bytes(A.astype("<i2").tobytes())
    pairs = Path(tmp) / "pairs.txt"
    pairs.write_text(f"0 0 {n - 4} 0\n")
    out = subprocess.run([str(EXE), "bench", str(n), str(n), str(b), "block", field, str(pairs), str(d), str(a)],
                         check=True, capture_output=True, text=True).stdout.splitlines()
    return json.loads(out[0]), json.loads(out[-1])


def krt_roots(n, x, tmp):
    f = Path(tmp) / "x.i16"
    f.write_bytes(x.astype("<i2").tobytes())
    pairs = Path(tmp) / "pairs.txt"
    pairs.write_text(f"0 0 {n - 4} 0\n")
    out = subprocess.run([str(KRT), str(n), str(n), "4", str(pairs), str(f)], check=True, capture_output=True, text=True).stdout.splitlines()
    head, proof = json.loads(out[0]), json.loads(out[-1])
    assert proof["verified"]
    return head["pos_root"], head["m_root"]


def main(out_csv):
    rng = np.random.default_rng(2026)
    total = nworlds = 0
    for n in (8, 16, 32, 64):
        k = len(switches(n))
        if n == 8:
            worlds = [np.array([(v >> j) & 1 for j in range(k)]) for v in range(2 ** k)]
        else:
            worlds = [np.zeros(k, int), np.ones(k, int)] + [np.eye(k, dtype=int)[j] for j in range(0, k, max(1, k // 16))]
            worlds += [rng.integers(0, 2, k) for _ in range(16)]
        total += check_python(n, worlds, rng)
        nworlds += len(worlds)
        print(f"[python] n={n} switches={k} worlds={len(worlds)}", file=sys.stderr)
    print(f"[python] {total} predicted levels checked", file=sys.stderr)
    nkrt = 0
    with tempfile.TemporaryDirectory() as tmp:
        for n in (8, 16, 32, 64):
            k = len(switches(n))
            ws = [np.zeros(k, int), np.ones(k, int)] + [rng.integers(0, 2, k) for _ in range(6)]
            base = None
            for bits in ws:
                D, A = world(n, bits)
                roots = krt_roots(n, D, tmp) + krt_roots(n, A, tmp)
                base = base or roots
                assert roots == base, (n, roots, base)
                nkrt += 1
    print(f"[ordering] {nkrt} worlds, per-layer ordering roots identical", file=sys.stderr)
    checks = {"predicted_levels": total, "worlds": nworlds, "projections": 25, "monotone_tables": 10, "ordering_worlds": nkrt}
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for n in (8, 16, 32, 64, 128, 256, 512, 1024):
            k = len(switches(n))
            D, A = world(n, np.zeros(k, int))
            P = path_mask(n)
            # one flipped switch: the difference level drops to -1 under the same prover
            one = np.zeros(k, int)
            one[k // 2] = 1
            Df, Af = world(n, one)
            for b in (3, 4, 5):
                if 2 ** b > n:
                    continue
                hm, minus = native(n, b, "1,-1", tmp, D, A)
                hp, plus = native(n, b, "1,1", tmp, D, A)
                assert minus["ok"] and plus["ok"] and minus["B"] == 0 and plus["B"] == 0
                assert hm["root"] == hp["root"]
                assert minus["raw"] == (n >> b) ** 2 and minus["corridor"] == int(P.sum())
                assert plus["raw"] == 1 and plus["corridor"] == 1
                _, flip = native(n, b, "1,-1", tmp, Df, Af)
                assert flip["ok"] and flip["B"] == -1
                rows.append(dict(n=n, b=b, switches=k, path_cells=int(P.sum()), root=hm["root"],
                                 plus_raw=plus["raw"], minus_raw=minus["raw"], buckets=(n >> b) ** 2,
                                 plus_bytes=plus["bytes"], minus_bytes=minus["bytes"], download_bytes=4 * n * n,
                                 plus_verify_ms=plus.get("verify_ms"), minus_verify_ms=minus.get("verify_ms")))
                print(f"[native] n={n} b={b} sum {plus['bytes']} B, difference {minus['bytes']} B", file=sys.stderr)
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    Path(out_csv).with_suffix(".json").write_text(json.dumps(checks) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
