"""Independent checker for the ordering baseline's serialized proofs (krt_baseline with KRT_DUMP=<dir>).

Uses only hashlib and the proof bytes; it never reads the grid, the index or C++ state. Inputs: the header line
of krt_baseline's output (roots, depths, q, cols), the pairs file and the dump directory. For each proof it
recomputes both Merkle roots and the range minimum, and checks the level against krt_baseline's reported B.

  python verify_krt_proofs.py <krt_output.jsonl> <pairs.txt> <dump_dir>
"""
import hashlib, json, struct, sys
from pathlib import Path

INT32_MAX = 2**31 - 1


def H(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def check(buf, hdr, sr, sc, ur, uc):
    q, cols = hdr["q"], hdr["cols"]
    bsz = 1 << q
    at = 0

    def u32():
        nonlocal at
        if at + 4 > len(buf):
            raise ValueError("short")
        v = struct.unpack_from("<I", buf, at)[0]; at += 4; return v

    def i32():
        v = u32(); return v - (1 << 32) if v >= 1 << 31 else v

    def h32():
        nonlocal at
        if at + 32 > len(buf):
            raise ValueError("short")
        v = buf[at:at + 32]; at += 32; return v

    s, u = sr * cols + sc, ur * cols + uc
    known, pos = {}, {}
    for bk in sorted({s >> q, u >> q}):
        if u32() != bk:
            return None
        vals = [u32() for _ in range(bsz)]
        for i, v in enumerate(vals):
            pos[bk * bsz + i] = v
        known[(0, bk)] = H(b"".join(struct.pack("<I", v) for v in vals))
    for lv in range(hdr["pos_depth"]):
        for p in sorted({i // 2 for (l, i) in known if l == lv}):
            c = [known[(lv, 2 * p + z)] if (lv, 2 * p + z) in known else h32() for z in (0, 1)]
            known[(lv + 1, p)] = H(c[0], c[1])
    if known[(hdr["pos_depth"], 0)].hex() != hdr["pos_root"]:
        return None
    a, b = sorted((pos[s], pos[u]))
    if a == b:
        return None
    lb, rb = a >> q, (b - 1) >> q
    mk, best = {}, INT32_MAX
    for bk in sorted({lb, rb}):
        if u32() != bk:
            return None
        vals = [i32() for _ in range(bsz)]
        for i, v in enumerate(vals):
            if a <= bk * bsz + i < b:
                best = min(best, v)
        mk[(0, bk)] = (min(vals), H(b"".join(struct.pack("<i", v) for v in vals)))
    lo, hi, lv, cover = lb + 1, rb, 0, []
    while lo < hi:
        if lo & 1:
            cover.append((lv, lo)); lo += 1
        if hi & 1:
            hi -= 1; cover.append((lv, hi))
        lo >>= 1; hi >>= 1; lv += 1
    for lv, i in sorted(cover):
        if u32() != (lv << 27) | i:
            return None
        m = i32(); mk[(lv, i)] = (m, h32()); best = min(best, m)
    for lv in range(hdr["m_depth"]):
        for p in sorted({i // 2 for (l, i) in mk if l == lv}):
            c = []
            for z in (0, 1):
                if (lv, 2 * p + z) in mk:
                    c.append(mk[(lv, 2 * p + z)])
                else:
                    hh = h32(); c.append((i32(), hh))
            mk[(lv + 1, p)] = (min(c[0][0], c[1][0]),
                               H(struct.pack("<i", c[0][0]), c[0][1], struct.pack("<i", c[1][0]), c[1][1]))
    if mk[(hdr["m_depth"], 0)][1].hex() != hdr["m_root"] or at != len(buf):
        return None
    return best


def main():
    lines = [json.loads(l) for l in open(sys.argv[1])]
    hdr, rows = lines[0], lines[1:]
    pairs = [tuple(map(int, l.split())) for l in open(sys.argv[2]) if l.strip()]
    d = Path(sys.argv[3])
    n = ok = 0
    for k, (row, pr) in enumerate(zip(rows, pairs)):
        f = d / f"{k}.bin"
        if not f.exists():
            continue
        n += 1
        buf = f.read_bytes()
        B = check(buf, hdr, *pr)
        good = B == row["B"] and len(buf) == row["bytes"]
        # tamper test: flip one byte; the proof must then be rejected or give a different level
        t = bytearray(buf); t[len(t) // 2] ^= 1
        good = good and check(bytes(t), hdr, *pr) is None
        ok += good
    print(json.dumps({"proofs": n, "accepted_and_matching": ok, "tampered_rejected_included": True}))
    sys.exit(0 if n == ok and n > 0 else 1)


if __name__ == "__main__":
    main()
