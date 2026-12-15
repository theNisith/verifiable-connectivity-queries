"""Fairer byte model. Tree leaves are k×k buckets (k = 2^b) of raw int16 values.
Bucket hash = H(min,max,H(raw)); internal hash = H(min,max,H(4 child hashes)).
Revealing a node at level < b reveals its whole bucket raw (2·4^b B).
Revealing a summary node at level ≥ b costs 6 B (min,max,count) + 32 B (digest of children/raw).
Sibling hashes the client cannot derive cost 32 B. Shared paths counted once."""
def fair_bytes(nodes, b, top):
    raw, summ = set(), set()
    for l, i, j in nodes:
        if l < b:
            s = b - l; raw.add((b, i >> s, j >> s))
        else:
            summ.add((l, i, j))
    summ -= raw  # raw bucket also gives its summary
    # summary nodes whose all 4 children are revealed could be derived; ignore (rare, conservative for blocks)
    revealed = raw | summ; known = set()
    for l, i, j in revealed:
        while l <= top:
            known.add((l, i, j)); l, i, j = l + 1, i // 2, j // 2
    need = set()
    for l, i, j in revealed:
        while l < top:
            pi, pj = i // 2, j // 2
            for di in (0, 1):
                for dj in (0, 1):
                    sib = (l, 2 * pi + di, 2 * pj + dj)
                    if sib not in known: need.add(sib)
            l, i, j = l + 1, pi, pj
    return 2 * (4 ** b) * len(raw) + 38 * len(summ) + 32 * len(need)

def best(nodes, top, bmax=5):
    return min((fair_bytes(nodes, b, top), b) for b in range(0, bmax + 1))
