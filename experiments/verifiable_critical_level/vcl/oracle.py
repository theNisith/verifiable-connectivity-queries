"""Exhaustive reference: critical level by thresholded BFS (independent of the server code)."""

from collections import deque

import numpy as np


def connected(values, mask, s, u, t):
    active = mask & (values >= t)
    if not (active[s] and active[u]):
        return False
    rows, cols = values.shape
    seen = {s}
    queue = deque([s])
    while queue:
        r, c = queue.popleft()
        if (r, c) == u:
            return True
        for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= rr < rows and 0 <= cc < cols and active[rr, cc] and (rr, cc) not in seen:
                seen.add((rr, cc))
                queue.append((rr, cc))
    return False


def critical_level(values, mask, s, u):
    values = np.asarray(values, dtype=np.int32)
    levels = sorted(set(values[mask].tolist()), reverse=True)
    for t in levels:
        if connected(values, mask, s, u, t):
            return t
    return None
