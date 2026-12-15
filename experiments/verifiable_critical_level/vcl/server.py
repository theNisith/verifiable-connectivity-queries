"""Untrusted server: critical levels, witnesses and evidence (Theorems 1 and 4).

Cells are flat indices r*C + c. NEG_INF marks B = -infinity.
"""

import heapq
from collections import deque

import numpy as np

NEG_INF = None
UP, DOWN, LEFT, RIGHT = "U", "D", "L", "R"
STEP = {UP: (-1, 0), DOWN: (1, 0), LEFT: (0, -1), RIGHT: (0, 1)}


class Grid:
    def __init__(self, archive):
        self.archive = archive
        self.rows, self.cols = archive.values.shape
        self.x = archive.values.astype(np.int32).ravel()
        self.valid = archive.mask.ravel()
        self.layout = archive.layout

    def rc(self, v):
        return divmod(v, self.cols)

    def neighbours(self, v):
        r, c = divmod(v, self.cols)
        if r:
            yield v - self.cols
        if r + 1 < self.rows:
            yield v + self.cols
        if c:
            yield v - 1
        if c + 1 < self.cols:
            yield v + 1

    def tile(self, v):
        return self.layout.tile_of(divmod(v, self.cols))


def critical_level(grid, s, u):
    """Widest (max-min) path search. Returns (B, parent map) with B = NEG_INF if none."""
    if not (grid.valid[s] and grid.valid[u]):
        return NEG_INF, None
    best = {s: int(grid.x[s])}
    parent = {s: None}
    heap = [(-best[s], s)]
    done = set()
    while heap:
        negw, v = heapq.heappop(heap)
        if v in done:
            continue
        done.add(v)
        if v == u:
            return -negw, parent
        for w in grid.neighbours(v):
            if not grid.valid[w] or w in done:
                continue
            width = min(-negw, int(grid.x[w]))
            if width > best.get(w, -10**9):
                best[w] = width
                parent[w] = v
                heapq.heappush(heap, (-width, w))
    return NEG_INF, None


def _trace(parent, u):
    path = []
    while u is not None:
        path.append(u)
        u = parent[u]
    return path[::-1]


def widest_path_first(grid, s, u, B, parent):
    return _trace(parent, u)


def tile_cost(grid, tile, B):
    """Evidence bytes a path cell in `tile` forces at level B (beyond leaf + auth path)."""
    leaf = grid.archive.leaves[tile]
    full = leaf.valid_count == grid.layout.cells(tile)
    if leaf.minimum >= B:
        return 0 if full else len(grid.archive.mask_bytes[tile])
    extra = len(grid.archive.payloads[tile])
    return extra if full else extra + len(grid.archive.mask_bytes[tile])


def widest_path_tile_aware(grid, s, u, B, parent=None, leaf_cost=None):
    """Dijkstra on G_B charging a tile's evidence cost when the path enters it (Theorem 5 heuristic)."""
    if leaf_cost is None:
        leaf_cost = 72 + 32 * (len(grid.archive.levels) - 1)
    entry = {}
    def cost(t):
        if t not in entry:
            entry[t] = leaf_cost + tile_cost(grid, t, B)
        return entry[t]
    start = (cost(grid.tile(s)), 0)
    dist = {s: start}
    prev = {s: None}
    heap = [(start, s)]
    while heap:
        d, v = heapq.heappop(heap)
        if d != dist[v]:
            continue
        if v == u:
            return _trace(prev, u)
        tv = grid.tile(v)
        for w in grid.neighbours(v):
            if not grid.valid[w] or grid.x[w] < B:
                continue
            tw = grid.tile(w)
            nd = (d[0] + (cost(tw) if tw != tv else 0), d[1] + 1)
            if w not in dist or nd < dist[w]:
                dist[w] = nd
                prev[w] = v
                heapq.heappush(heap, (nd, w))
    raise AssertionError("no path at the critical level")


def component(grid, start, keep):
    seen = {start}
    queue = deque([start])
    while queue:
        v = queue.popleft()
        for w in grid.neighbours(v):
            if w not in seen and keep(w):
                seen.add(w)
                queue.append(w)
    return seen


def coboundary(grid, inside):
    """Primal edges leaving `inside`, as (row, col, dir, tag) with tag the outside endpoint (or None = exterior)."""
    edges = []
    for v in inside:
        r, c = divmod(v, grid.cols)
        for d, (dr, dc) in STEP.items():
            rr, cc = r + dr, c + dc
            if not (0 <= rr < grid.rows and 0 <= cc < grid.cols):
                edges.append((r, c, d, None))
                continue
            w = rr * grid.cols + cc
            if w not in inside:
                edges.append((r, c, d, w))
    return edges


def barrier_component(grid, s, u, B):
    """Theorem 1 construction: coboundary of the smaller endpoint component in G_{B+1}."""
    if B is NEG_INF:
        keep = lambda w: bool(grid.valid[w])
    else:
        keep = lambda w: bool(grid.valid[w]) and grid.x[w] > B
    sides = [component(grid, e, keep) for e in (s, u)]
    edges = [coboundary(grid, side) for side in sides]
    return min(edges, key=len)


def min_vertex_cut(grid, s, u, B):
    """Minimum set of low valid cells separating s from u in the valid graph (unit-capacity max flow)."""
    n = grid.rows * grid.cols
    INF = 1 << 30
    head = {}
    to, cap, nxt = [], [], []
    def add(a, b, c):
        for x, y, z in ((a, b, c), (b, a, 0)):
            to.append(y); cap.append(z); nxt.append(head.get(x, -1)); head[x] = len(to) - 1
    for v in range(n):
        if not grid.valid[v]:
            continue
        low = grid.x[v] <= B and v not in (s, u)
        add(2 * v, 2 * v + 1, 1 if low else INF)
        for w in grid.neighbours(v):
            if grid.valid[w]:
                add(2 * v + 1, 2 * w, INF)
    source, sink = 2 * s + 1, 2 * u
    while True:
        prev = {source: -1}
        queue = deque([source])
        while queue and sink not in prev:
            a = queue.popleft()
            e = head.get(a, -1)
            while e != -1:
                if cap[e] > 0 and to[e] not in prev:
                    prev[to[e]] = e
                    queue.append(to[e])
                e = nxt[e]
        if sink not in prev:
            break
        node = sink
        while node != source:
            e = prev[node]
            cap[e] -= 1
            cap[e ^ 1] += 1
            node = to[e ^ 1]
    reach = set(prev)
    return {v for v in range(n) if grid.valid[v] and 2 * v in reach and 2 * v + 1 not in reach}


def barrier_mincut(grid, s, u, B):
    """Theorem 4: minimum low-cell separator, expressed as the coboundary of the smaller side."""
    cut = min_vertex_cut(grid, s, u, B)
    keep = lambda w: bool(grid.valid[w]) and w not in cut
    sides = [component(grid, e, keep) for e in (s, u)]
    edges = [coboundary(grid, side) for side in sides]
    return min(edges, key=len)


def canonical(grid, r, c, d):
    """Map a cell-side to a canonical primal edge key (interior edges stored from upper/left cell)."""
    if d == LEFT and c > 0:
        return (r, c - 1, RIGHT)
    if d == UP and r > 0:
        return (r - 1, c, DOWN)
    return (r, c, d)
