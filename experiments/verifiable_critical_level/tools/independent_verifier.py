"""Second verifier for certificates of the format VCL2, written from the article and the byte layout of the
certificates. It shares no code with vcl_native.cpp.

  python independent_verifier.py <manifest> <certificate> <weights[;offset[;mask]]> <sr> <sc> <ur> <uc>

It differs from the native verifier on purpose: bounds are Python integers, the hash tree is checked top-down by recursion,
and the ring is tested by the winding number of its polyline around the two cell centers in exact rational arithmetic, not
by the parity of its crossings with a reference walk.
"""
import hashlib
import sys

VOID, EXT = -32768, "ext"
BOTTOM = -(2**31)


class Reject(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Reject(why)


def sha(*parts):
    return hashlib.sha256(b"".join(parts)).digest()


def i16(v):
    return int(v).to_bytes(2, "little", signed=True)


class Input:
    def __init__(self, data):
        self.d, self.p = bytes(data), 0

    def take(self, n):
        need(self.p + n <= len(self.d), "truncated")
        self.p += n
        return self.d[self.p - n:self.p]

    def byte(self):
        return self.take(1)[0]

    def var(self):
        v = 0
        for k in range(10):
            b = self.byte()
            v |= (b & 127) << (7 * k)
            if b < 128:
                return v & (2**64 - 1)
        raise Reject("long integer")

    def many(self, size):
        n = self.var()
        need(n * size <= len(self.d) - self.p, "count too large")
        return n

    def shorts(self, n):
        b = self.take(2 * n)
        return [int.from_bytes(b[2 * k:2 * k + 2], "little", signed=True) for k in range(n)]

    def bounds(self, m):
        v = self.shorts(2 * m)
        need(all(v[2 * k] <= v[2 * k + 1] for k in range(m)), "minimum above maximum")
        return tuple(zip(v[::2], v[1::2]))

    def block(self, L, ext=False):
        l = self.byte()
        if l == 255:
            need(ext, "exterior not allowed")
            return EXT
        need(l <= L, "level")
        i, j = self.var(), self.var()
        need(max(i, j) < 1 << (L - l), "position")
        return l, i, j


def field(spec, m):
    p = spec.split(";")
    w = [int(x) for x in p[0].split(",")]
    off, mask = (int(p[1]) if len(p) > 1 else 0), (int(p[2]) if len(p) > 2 else -1)
    need(len(w) == m and -1 <= mask < m, "field")
    if mask >= 0:
        w[mask] = 0
    need(abs(off) + 32768 * sum(map(abs, w)) < 2**31 - 2, "field range")
    return w, off, mask


def interval(st, f):
    """(lower bound over all cells, upper bound over the defined cells); None means that no such bound exists."""
    w, off, mask = f
    lo = hi = off
    for k, (a, b) in enumerate(st):
        if k == mask:
            lo = None if a <= 0 else lo
            hi = None if b <= 0 else hi
        elif w[k]:
            lo = None if a == VOID or lo is None else lo + min(w[k] * a, w[k] * b)
            hi = None if b == VOID or hi is None else hi + max(w[k] * a, w[k] * b)
    return lo, hi


def box(q):
    l, i, j = q
    return i << l, (i + 1) << l, j << l, (j + 1) << l


def winding(poly, y, x):
    """Winding number of a closed polygon around (y, x), all coordinates integers; the point must not lie on it."""
    n = 0
    for (y0, x0), (y1, x1) in zip(poly, poly[1:] + poly[:1]):
        side = (x1 - x0) * (y - y0) - (x - x0) * (y1 - y0)
        if side == 0 and min(y0, y1) <= y <= max(y0, y1) and min(x0, x1) <= x <= max(x0, x1):
            raise Reject("ring passes through a query cell center")
        if y0 <= y < y1 and side < 0:
            n += 1
        elif y1 <= y < y0 and side > 0:
            n -= 1
    return n


def verify(manifest, cert, spec, s, u):
    rows, cols, L, b, m, root = manifest
    f, k, rd = field(spec, m), 1 << b, Input(cert)
    need(all(0 <= q[0] < rows and 0 <= q[1] < cols for q in (s, u)), "query outside the raster")
    need(rd.take(4) == b"VCL2", "magic")
    kind = rd.byte()
    z = rd.var()
    B = (z >> 1) ^ -(z & 1)
    need(kind <= 2 and BOTTOM <= B < 2**31, "header")
    low = (lambda h: h is None) if B == BOTTOM else (lambda h: h is None or h <= B)

    def node(l, i, j, st, digest):
        flat = b"".join(i16(v) for ab in st for v in ab)
        return sha(bytes([0 if l == b else 1, l, m]), i.to_bytes(4, "little"), j.to_bytes(4, "little"), flat, digest)

    raw, given = {}, {}
    for _ in range(rd.many(2 + 2 * m * k * k)):
        i, j = rd.var(), rd.var()
        need(max(i, j) < 1 << (L - b) and (b, i, j) not in given, "bucket")
        v = rd.shorts(m * k * k)
        layers = [v[q * k * k:(q + 1) * k * k] for q in range(m)]
        raw[i, j] = layers
        st = tuple((min(a), max(a)) for a in layers)
        given[b, i, j] = st, node(b, i, j, st, sha(b"\x10", b"".join(map(i16, v))))
    for _ in range(rd.many(4 * m + 33)):
        q = rd.block(L)
        need(q[0] >= b and q not in given, "summary")
        st = rd.bounds(m)
        given[q] = st, node(*q, st, rd.take(32))
    corridor = [rd.block(L) for _ in range(rd.many(1))]
    ring = [rd.block(L, True) for _ in range(rd.many(1))]
    sib = [(rd.bounds(m), rd.take(32)) for _ in range(rd.many(4 * m + 32))]
    need(rd.p == len(rd.d), "trailing bytes")
    need(given, "no evidence")

    # Which nodes must be recomputed: all proper ancestors of a revealed node. Siblings come in the order level, row, column.
    inner = {(l, i >> (l - q), j >> (l - q)) for q, i, j in given for l in range(q + 1, L + 1)}
    order = sorted({(l - 1, 2 * i + a, 2 * j + c) for l, i, j in inner for a in (0, 1) for c in (0, 1)} - inner - set(given),
                   key=lambda q: (q[0], q[1] >> 1, q[2] >> 1, q[1], q[2]))
    need(len(order) == len(sib), "number of siblings")
    outside, known = dict(zip(order, sib)), {}

    def value(q):  # top-down: a node's bounds and hash, from its children if one of them is evidence
        if q in outside:
            return outside[q]
        if q not in inner:
            known[q] = given[q][0]
            return given[q]
        l, i, j = q
        ch = [value((l - 1, 2 * i + a, 2 * j + c)) for a in (0, 1) for c in (0, 1)]
        st = tuple((min(c[0][z][0] for c in ch), max(c[0][z][1] for c in ch)) for z in range(m))
        h = node(l, i, j, st, sha(b"\x11", *(c[1] for c in ch)))
        need(q not in given or given[q][1] == h, "revealed node does not match its children")
        known[q] = st
        return st, h

    top, h = value((L, 0, 0))
    need(h == root, "root")

    def bounds(q):
        l, i, j = q
        if l >= b:
            need(q in known, "block without evidence")
            return interval(known[q], f)
        cell = raw.get((i >> (b - l), j >> (b - l)))
        need(cell is not None, "bucket not revealed")
        r0, r1, c0, c1 = box(q)
        part = [[a[(r % k) * k + c % k] for r in range(r0, r1) for c in range(c0, c1)] for a in cell]
        return interval([(min(a), max(a)) for a in part], f)

    def holds(q, p):
        r0, r1, c0, c1 = box(q)
        return r0 <= p[0] < r1 and c0 <= p[1] < c1

    if B == BOTTOM:
        need(not corridor, "corridor for no level")
    else:
        need(corridor and holds(corridor[0], s) and holds(corridor[-1], u), "corridor ends")
        for q in corridor:
            lo = bounds(q)[0]
            need(lo is not None and lo >= B, "corridor block")
        for p, q in zip(corridor, corridor[1:]):
            (a0, a1, a2, a3), (b0, b1, b2, b3) = box(p), box(q)
            dr, dc = min(a1, b1) - max(a0, b0), min(a3, b3) - max(a2, b2)
            need(dr >= 0 and dc >= 0 and dr + dc > 0, "corridor step")
    if kind == 2:
        need(low(interval(top, f)[1]), "values above the level")
        return B
    if kind == 1:
        need(len(ring) == 1 and ring[0] != EXT and (holds(ring[0], s) or holds(ring[0], u)), "endpoint block")
        need(low(bounds(ring[0])[1]), "endpoint value")
        return B
    # Ring, in units of 1/2 cell. The exterior is a detour outside the grid, along whose border the polyline is completed.
    need(len(ring) >= 2, "short ring")
    N, poly, n = 1 << L, [], len(ring)
    mid = lambda q: ((lambda t: (t[0] + t[1], t[2] + t[3]))(box(q)))

    def leave(q):  # where a block meets the border, in the article's order: top, bottom, left, right
        (r0, r1, c0, c1), (y, x) = box(q), mid(q)
        for hit, p in ((r0 == 0, (0, x)), (r1 == N, (2 * N, x)), (c0 == 0, (y, 0)), (c1 == N, (y, 2 * N))):
            if hit:
                return p
        raise Reject("block does not touch the border")

    def push(p):  # radially out of the grid, to the frame at distance 2
        y, x = p
        return (-4, x) if y == 0 else (2 * N + 4, x) if y == 2 * N else (y, -4) if x == 0 else (y, 2 * N + 4)

    def around(p, q):  # walk on the frame from p to q, clockwise
        E = 2 * N + 4
        corner = [(-4, -4), (-4, E), (E, E), (E, -4)]

        def pos(z):
            y, x = z
            return (0, x) if y == -4 else (1, y) if x == E else (2, -x) if y == E else (3, -y)
        out, (a, t), (c, v) = [], pos(p), pos(q)
        while a != c or t > v:
            a = (a + 1) % 4
            out.append(corner[a])
            t = -10**9
            if len(out) > 5:
                break
        return out

    for z in range(n):
        q, nx = ring[z], ring[(z + 1) % n]
        need(q != EXT or EXT not in (nx, ring[z - 1]), "exterior twice")
        if q != EXT:
            need(low(bounds(q)[1]), "ring block")
            poly.append(mid(q))
            if nx == EXT:
                p = leave(q)
                poly += [p, push(p)]
            else:
                (a0, a1, a2, a3), (b0, b1, b2, b3) = box(q), box(nx)
                r0, r1, c0, c1 = max(a0, b0), min(a1, b1), max(a2, b2), min(a3, b3)
                need(r0 <= r1 and c0 <= c1, "ring step")
                poly.append((r0 + r1, c0 + c1))
        else:
            before, after = push(leave(ring[z - 1])), push(leave(nx))
            poly += around(before, after) + [after, leave(nx)]
    # centers of the two cells, moved like the reference walk's ends by (0.0131, 0.0173) of a cell; units of 1/20000 cell
    poly = [(10000 * y, 10000 * x) for y, x in poly]
    ws, wu = (winding(poly, 20000 * r + 10262, 20000 * c + 10346) for r, c in (s, u))
    need((ws - wu) % 2 == 1, "ring does not separate")
    return B


def read_manifest(path):
    t = open(path).read().split()
    return (*map(int, t[:5]), bytes.fromhex(t[5]))


if __name__ == "__main__":
    a = sys.argv
    try:
        print("ACCEPT", verify(read_manifest(a[1]), open(a[2], "rb").read(), a[3], (int(a[4]), int(a[5])), (int(a[6]), int(a[7]))))
    except Reject as e:
        print("REJECT", e)
        sys.exit(3)
