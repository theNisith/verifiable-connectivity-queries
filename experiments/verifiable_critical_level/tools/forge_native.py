"""Deliberate forgeries against both certificate verifiers.

  python forge_native.py <path of vcl_native> [seed] [rasters]

A forger that knows the whole raster and the format builds certificates from scratch: valid hash paths for any set of nodes, any
claimed level, any corridor and any ring. Random forgeries break the rules anywhere. Targeted ones break exactly one rule each and
would be accepted if the verifier did not check it. Every certificate goes to the native verifier and to independent_verifier.py. The two
must agree, and an accepted level must equal the true one, computed by exhaustive search.
"""
import collections
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import independent_verifier as iv

VOID, EXT, BOTTOM = iv.VOID, iv.EXT, iv.BOTTOM


def var(v):
    v &= 2**64 - 1
    out = bytearray()
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    return bytes(out + bytes([v]))


class Tree:
    def __init__(self, layers, b):
        self.rows, self.cols, self.m, self.b = len(layers[0]), len(layers[0][0]), len(layers), b
        self.L = b
        while 1 << self.L < max(self.rows, self.cols):
            self.L += 1
        n = self.n = 1 << self.L
        self.v = [[[a[r][c] if r < self.rows and c < self.cols else VOID for c in range(n)] for r in range(n)] for a in layers]
        self.st, self.D, self.h = {}, {}, {}
        for l in range(self.L + 1):
            for i in range(n >> l):
                for j in range(n >> l):
                    if l == 0:
                        s = tuple((a[i][j], a[i][j]) for a in self.v)
                    else:
                        ch = [self.st[l - 1, 2 * i + a, 2 * j + c] for a in (0, 1) for c in (0, 1)]
                        s = tuple((min(x[z][0] for x in ch), max(x[z][1] for x in ch)) for z in range(self.m))
                    self.st[l, i, j] = s
                    if l == b:
                        self.D[l, i, j] = iv.sha(b"\x10", b"".join(map(iv.i16, self.bucket(i, j))))
                    elif l > b:
                        self.D[l, i, j] = iv.sha(b"\x11", *(self.h[l - 1, 2 * i + a, 2 * j + c] for a in (0, 1) for c in (0, 1)))
                    if l >= b:
                        self.h[l, i, j] = self.hash((l, i, j), s, self.D[l, i, j])
        self.root = self.h[self.L, 0, 0]

    def hash(self, q, st, D):
        l, i, j = q
        return iv.sha(bytes([0 if l == self.b else 1, l, self.m]), i.to_bytes(4, "little"), j.to_bytes(4, "little"),
                      b"".join(iv.i16(x) for ab in st for x in ab), D)

    def bucket(self, i, j):
        k = 1 << self.b
        return [a[i * k + r][j * k + c] for a in self.v for r in range(k) for c in range(k)]


def evidence(t, blocks):
    """Buckets, summaries and siblings that authenticate the given blocks, as lists that a forger may still change."""
    raw = {(i >> (t.b - l), j >> (t.b - l)) for l, i, j in blocks if l < t.b}
    sums = {q for q in blocks if q[0] >= t.b and not (q[0] == t.b and q[1:] in raw)}
    given = sums | {(t.b, *q) for q in raw}
    inner = {(l, i >> (l - q), j >> (l - q)) for q, i, j in given for l in range(q + 1, t.L + 1)}
    order = sorted({(l - 1, 2 * i + a, 2 * j + c) for l, i, j in inner for a in (0, 1) for c in (0, 1)} - inner - given,
                   key=lambda q: (q[0], q[1] >> 1, q[2] >> 1, q[1], q[2]))
    return ([[i, j, t.bucket(i, j)] for i, j in sorted(raw)], [[q, [list(x) for x in t.st[q]], t.D[q]] for q in sorted(sums)],
            [[[list(x) for x in t.st[q]], t.h[q]] for q in order])


def pack(kind, B, raw, sums, corridor, ring, sibs):
    pos = lambda q: b"\xff" if q == EXT else bytes([q[0]]) + var(q[1]) + var(q[2])
    st = lambda s: b"".join(iv.i16(x) for ab in s for x in ab)
    z = (B << 1) ^ (B >> 63)
    return b"".join([b"VCL2", bytes([kind]), var(z), var(len(raw)), *(var(i) + var(j) + b"".join(map(iv.i16, v)) for i, j, v in raw),
                     var(len(sums)), *(pos(q) + st(s) + D for q, s, D in sums), var(len(corridor)), *map(pos, corridor),
                     var(len(ring)), *map(pos, ring), var(len(sibs)), *(st(s) + h for s, h in sibs)])


def straight(s, u):  # the cells from s along its row and then along the column of u
    a, b = (1 if u[1] >= s[1] else -1), (1 if u[0] >= s[0] else -1)
    return [(0, s[0], c) for c in range(s[1], u[1] + a, a)] + [(0, r, u[1]) for r in range(s[0] + b, u[0] + b, b) if s[0] != u[0]]


def main(exe, seed=1, rasters=60):
    R = random.Random(seed)
    tmp = Path(tempfile.mkdtemp())
    count, reasons, wrong, differ = collections.Counter(), collections.Counter(), [], []

    for trial in range(rasters):
        rows, cols, m, b = R.randint(3, 16), R.randint(3, 16), R.choice([1, 1, 2]), R.choice([0, 1, 2])
        top = R.choice([3, 6, 12])
        layers = [[[VOID if R.random() < 0.08 else R.randint(0, top) for _ in range(cols)] for _ in range(rows)] for _ in range(m)]
        if trial % 2:  # two warm places, each in its own basin, so that many closed walks separate them
            two = [(R.randrange(rows), R.randrange(cols)) for _ in range(2)]
            for a in layers[:1]:
                for r in range(rows):
                    for c in range(cols):
                        near = min(max(abs(r - x), abs(c - y)) for x, y in two)
                        a[r][c] = top + 1 + R.randint(0, 2) if near < 2 else R.randint(0, 2) if near == 2 else a[r][c]
        weights, spec = ([1], "1") if m == 1 else R.choice([([1, -1], "1,-1"), ([2, 1], "2,1"), ([-1, 1], "-1,1")])
        t = Tree(layers, b)
        man = (rows, cols, t.L, b, m, t.root)
        (tmp / "m").write_text(f"{rows} {cols} {t.L} {b} {m} {t.root.hex()}\n")
        f = [[None if any(a[r][c] == VOID for a in t.v) else sum(w * a[r][c] for w, a in zip(weights, t.v)) for c in range(t.n)] for r in range(t.n)]
        fld = (weights, 0, -1)
        near4 = lambda r, c: [(r + a, c + d) for a, d in ((1, 0), (-1, 0), (0, 1), (0, -1)) if 0 <= r + a < t.n and 0 <= c + d < t.n]
        values = sorted({x for a in f for x in a if x is not None})
        if not values:
            continue

        def reach(s, lev):
            if f[s[0]][s[1]] is None or f[s[0]][s[1]] < lev:
                return {}
            seen, todo = {s: None}, [s]
            for p in todo:
                for q in near4(*p):
                    if q not in seen and f[q[0]][q[1]] is not None and f[q[0]][q[1]] >= lev:
                        seen[q] = p
                        todo.append(q)
            return seen

        def truth(s, u):
            return max((x for x in values if u in reach(s, x)), default=BOTTOM)

        def grow(p, good):  # a random dyadic block around cell p that is good, not necessarily the largest
            l, q = 0, (0, *p)
            while l < t.L and R.random() < 0.7 and good((l + 1, p[0] >> (l + 1), p[1] >> (l + 1))):
                l += 1
                q = (l, p[0] >> l, p[1] >> l)
            return q

        def low(q, B):
            h = iv.interval(t.st[q], fld)[1]
            return h is None or (B != BOTTOM and h <= B)

        def high(q, B):
            x = iv.interval(t.st[q], fld)[0]
            return x is not None and x >= B

        def corridor(s, u, B, cheat):
            seen = reach(s, B) if not cheat else None
            if cheat or u not in seen:  # walk over anything
                p, path = s, [s]
                while p != u:
                    p = (p[0] + (u[0] > p[0]) - (u[0] < p[0]), p[1]) if p[0] != u[0] and (p[1] == u[1] or R.random() < 0.5) else (p[0], p[1] + (1 if u[1] > p[1] else -1))
                    path.append(p)
            else:
                path, p = [], u
                while p is not None:
                    path.append(p)
                    p = seen[p]
                path.reverse()
            out = []
            for p in path:
                q = grow(p, lambda q: high(q, B)) if high((0, *p), B) else (0, *p)
                if not out or out[-1] != q:
                    out.append(q)
            return out

        def walk(B, start):  # a random closed walk over low cells and the exterior, as blocks
            ok = lambda p: p == EXT or low((0, *p), B)
            border = [(r, c) for r in range(t.n) for c in range(t.n) if r in (0, t.n - 1) or c in (0, t.n - 1)]

            def next_to(p):
                if p == EXT:
                    return [q for q in border if ok(q)]
                n8 = [(p[0] + a, p[1] + d) for a in (-1, 0, 1) for d in (-1, 0, 1) if (a or d) and 0 <= p[0] + a < t.n and 0 <= p[1] + d < t.n]
                return [q for q in n8 if ok(q)] + ([EXT] if p in border else [])
            path = [start]
            for _ in range(R.randint(1, 30)):
                n = next_to(path[-1])
                if not n:
                    return None
                path.append(R.choice(n))
            back, todo = {path[-1]: None}, [path[-1]]
            for p in todo:
                if p == start:
                    break
                for q in next_to(p):
                    if q not in back:
                        back[q] = p
                        todo.append(q)
            if start not in back:
                return None
            tail, p = [], start
            while p is not None:
                tail.append(p)
                p = back[p]
            path += tail[::-1][1:-1]
            out = []
            for p in path:
                q = EXT if p == EXT else grow(p, lambda q: low(q, B))
                if not out or out[-1] != q:
                    out.append(q)
            while len(out) > 1 and out[0] == out[-1]:
                out.pop()
            return out

        def send(name, data, s, u, B):
            (tmp / "c").write_bytes(data)
            r = subprocess.run([exe, "verify", str(tmp / "m"), str(tmp / "c"), spec, *map(str, (*s, *u))], capture_output=True, text=True)
            a = int(r.stdout.split()[1]) if r.stdout.startswith("ACCEPT") else None
            assert a is not None or r.stdout.startswith("REJECT"), (r, name)
            try:
                e = iv.verify(man, data, spec, s, u)
            except iv.Reject as x:
                e = None
                why = str(x)
            count[name, "accepted" if a is not None else "refused"] += 1
            if a is None:
                reasons[r.stdout.strip()[7:]] += 1
            if a != e:
                differ.append((trial, name, s, u, B, a, e, r.stdout, "" if e is not None else why, data.hex() if len(data) < 3000 else ""))
            if a is not None and a != B or e is not None and e != B:
                wrong.append((trial, name, s, u, B, a, e))

        for _ in range(12):
            s, u = two if trial % 2 and R.random() < 0.7 else [(R.randrange(rows), R.randrange(cols)) for _ in range(2)]
            B = truth(s, u)
            cells = [(r, c) for r in range(t.n) for c in range(t.n)]
            claims = [B] + [x for x in values if x != B] + [values[-1] + 1, values[0] - 1, BOTTOM]
            if B != BOTTOM:
                claims += [B + 1, B - 1]
            for claim in [B] + R.sample(claims[1:], min(len(claims) - 1, 5)):
                real = claim == B
                corr = [] if claim == BOTTOM else corridor(s, u, claim, False)
                lows = [p for p in cells if low((0, *p), claim)]
                # endpoint witness and "nothing above the level", with true evidence
                for e in (s, u):
                    q = grow(e, lambda q: low(q, claim))
                    send("endpoint", pack(1, claim, *evidence(t, corr + [q])[:2], corr, [q], evidence(t, corr + [q])[2]), s, u, B)
                raw, sums, sibs = evidence(t, corr + [(t.L, 0, 0)])
                send("no witness", pack(2, claim, raw, sums, corr, [], sibs), s, u, B)
                if not lows:
                    continue
                for _ in range(6):
                    ring = walk(claim, R.choice(lows + [EXT]))
                    if not ring:
                        continue
                    ev = lambda c, w: evidence(t, c + [q for q in w if q != EXT] or [(t.L, 0, 0)])
                    raw, sums, sibs = ev(corr, ring)
                    send("ring", pack(0, claim, raw, sums, corr, ring, sibs), s, u, B)
                    # a ring with one step removed, replaced or repeated
                    bad = list(ring)
                    k = R.randrange(len(bad))
                    act = R.randrange(3)
                    if act == 0 and len(bad) > 2:
                        del bad[k]
                    elif act == 1:
                        bad[k] = R.choice([(0, *R.choice(cells)), EXT])
                    else:
                        bad.insert(k, R.choice([(0, *R.choice(cells)), EXT]))
                    raw, sums, sibs = ev(corr, bad)
                    send("broken ring", pack(0, claim, raw, sums, corr, bad, sibs), s, u, B)
                    # forged bounds: a summary, a sibling or a bucket value is changed so that a block passes, and a neighbor absorbs it
                    raw, sums, sibs = ev(corr, bad)
                    for _ in range(R.randint(1, 3)):
                        c = R.randrange(4)
                        if c == 0 and sums:
                            x = R.choice(sums)[1][R.randrange(m)]
                            x[:] = sorted([R.randint(-2, top + 2), x[R.randrange(2)]])
                        elif c == 1 and sibs:
                            x = R.choice(sibs)[0][R.randrange(m)]
                            x[:] = sorted([R.randint(-2, top + 2), x[R.randrange(2)]])
                        elif c == 2 and raw:
                            x = R.choice(raw)[2]
                            x[R.randrange(len(x))] = R.randint(-2, top + 2)
                        elif c == 3 and len(sums) > 1:
                            x, y = R.sample(sums, 2)
                            what = R.randrange(3)
                            x[what], y[what] = y[what], x[what]
                    send("forged bounds", pack(0, claim, raw, sums, corr, bad, sibs), s, u, B)
                    # evidence revealed twice, dropped, or out of order
                    raw, sums, sibs = ev(corr, ring)
                    x = R.choice([y for y in (raw, sums, sibs) if y])
                    k = R.randrange(len(x))
                    act = R.randrange(3)
                    if act == 0:
                        x.append(x[k])
                    elif act == 1:
                        del x[k]
                    else:
                        R.shuffle(x)
                    send("changed evidence", pack(0, claim, raw, sums, corr, ring, sibs), s, u, B)
                if claim != BOTTOM and B != BOTTOM and claim > B:  # a level that is too high, with a true ring at the claim if there is one
                    ring = walk(claim, R.choice(lows))
                    if ring:
                        cut = corridor(s, u, claim, True)
                        for c in (cut, cut[: len(cut) // 2 + 1], [cut[0], cut[-1]], [(t.L, 0, 0)]):
                            raw, sums, sibs = evidence(t, c + [q for q in ring if q != EXT])
                            send("false corridor", pack(0, claim, raw, sums, c, ring, sibs), s, u, B)
            # targeted forgeries: everything is right except for one rule
            line = straight(s, u)
            ev = lambda c, w=(): evidence(t, list(c) + [q for q in w if q != EXT])

            def lift(level_s):  # another raster in which the straight line is warm and s has the wanted value
                new = [[list(x) for x in a[:rows]] for a in t.v]
                for a in new:
                    for r in range(rows):
                        a[r] = a[r][:cols]
                for z, w in enumerate(weights):
                    for _, r, c in line:
                        new[z][r][c] = (9 if w > 0 else 0) if (r, c) != s or z else level_s
                        if (r, c) == s and z:
                            new[z][r][c] = 0
                return new
            if weights[0] > 0 and s != u:
                x = R.randint(0, 5)
                fake = Tree(lift(x), b)
                claim = weights[0] * x
                if claim != B:
                    raw, sums, sibs = evidence(fake, line)
                    send("another raster", pack(1, claim, raw, sums, line, [(0, *s)], sibs), s, u, B)
                    # the same false buckets under true summaries of all nodes above them
                    up = {(l, i >> (l - b), j >> (l - b)) for i, j, _ in raw for l in range(b + 1, t.L + 1)}
                    r2, s2, h2 = evidence(t, line + sorted(up))
                    s2 = [x for x in s2 if x[0][0] > b]
                    if t.L > b:
                        send("false child", pack(1, claim, raw, s2, line, [(0, *s)], h2), s, u, B)
            if B != BOTTOM:
                r, c = s
                if 0 < r < t.n - 1 and 0 < c < t.n - 1 and max(abs(r - u[0]), abs(c - u[1])) > 1:
                    ring = [(0, r + a, c + d) for a, d in ((-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1))]
                    for claim in (B - 1, values[0], values[0] - 1):
                        if claim < B:
                            corr = corridor(s, u, claim, False)
                            raw, sums, sibs = ev(corr, ring)
                            send("ring over warm cells", pack(0, claim, raw, sums, corr, ring, sibs), s, u, B)
                cold = [p for p in cells if f[p[0]][p[1]] is not None and f[p[0]][p[1]] < B and p not in (s, u)]
                if cold:
                    p = R.choice(cold)
                    claim = f[p[0]][p[1]]
                    corr = corridor(s, u, claim, False)
                    raw, sums, sibs = ev(corr, [(0, *p)])
                    send("cold block elsewhere", pack(1, claim, raw, sums, corr, [(0, *p)], sibs), s, u, B)
            top_f = values[-1]
            best = [p for p in cells if f[p[0]][p[1]] == top_f]
            if B < top_f:
                p = R.choice(best)
                raw, sums, sibs = ev([(0, *p), (t.L, 0, 0)])
                send("corridor elsewhere", pack(2, top_f, raw, sums, [(0, *p)], [], sibs), s, u, B)
                if f[s[0]][s[1]] == top_f == f[u[0]][u[1]]:
                    raw, sums, sibs = ev([(0, *s), (0, *u), (t.L, 0, 0)])
                    send("corridor with a gap", pack(2, top_f, raw, sums, [(0, *s), (0, *u)], [], sibs), s, u, B)
            for p in best:  # two warm cells that meet only in a corner
                q = (p[0] + 1, p[1] + R.choice([-1, 1]))
                if q in best and p != q:
                    B2 = truth(p, q)
                    if B2 < top_f:
                        raw, sums, sibs = ev([(0, *p), (0, *q), (t.L, 0, 0)])
                        send("corner contact", pack(2, top_f, raw, sums, [(0, *p), (0, *q)], [], sibs), p, q, B2)
                        break
    kinds = sorted({k for k, _ in count})
    for k in kinds:
        print(f"{k:18s} refused {count[k, 'refused']:7d}   accepted with the true level {count[k, 'accepted']:7d}")
    print("reasons given by the native verifier:", *(f"  {n:7d}  {k}" for k, n in reasons.most_common()), sep="\n")
    print("certificates", sum(count.values()), " wrong level accepted:", len(wrong), " verifiers disagree:", len(differ))
    for x in (wrong + differ)[:8]:
        print(x)
    return 1 if wrong or differ else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], *map(int, sys.argv[2:])))
