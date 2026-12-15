"""Certificate assembly (server side) and the independent client checker (Theorems 2, 3, 6)."""

import math
from dataclasses import dataclass, field

from .archive import (EMPTY_MAX, LeafFields, Layout, decode_mask, decode_payload,
                      root_from_path, sha)
from .server import (NEG_INF, STEP, Grid, barrier_component, barrier_mincut, canonical,
                     critical_level, widest_path_first, widest_path_tile_aware)

PATHS = {"first": widest_path_first, "tile": widest_path_tile_aware}
BARRIERS = {"component": barrier_component, "mincut": barrier_mincut}


@dataclass
class Evidence:
    leaf: LeafFields
    path: list
    mask: bytes = None
    payload: bytes = None


@dataclass
class Certificate:
    s: tuple
    u: tuple
    B: object                  # int or None (= -infinity)
    path: list                 # list of (r, c); empty if B is None
    blocked: tuple = None      # endpoint (r, c) if a blocked witness is used
    barrier: list = field(default_factory=list)  # (r, c, dir, tag) with tag in {"a", "b", "x"}
    evidence: dict = field(default_factory=dict)  # tile -> Evidence

    def size(self):
        """Bytes on the wire: evidence plus compact encodings of witnesses.

        Path: 8-byte header + 2 bits per step (chain code). Barrier: 8-byte header + 1 byte per
        edge (start cell amortised over a chain; this is the conservative per-edge figure used
        throughout). Evidence: leaf fields + auth path + optional mask/payload.
        """
        total = 16 + 8 + math.ceil(2 * max(len(self.path) - 1, 0) / 8)
        total += 8 + len(self.barrier) + (8 if self.blocked else 0)
        for ev in self.evidence.values():
            total += ev.leaf.size() + 32 * len(ev.path)
            total += len(ev.mask) if ev.mask is not None else 0
            total += len(ev.payload) if ev.payload is not None else 0
        return total


def _need(archive, needs, tile, mask=False, payload=False):
    have = needs.setdefault(tile, [False, False])
    full = archive.leaves[tile].valid_count == archive.layout.cells(tile)
    have[0] |= mask and not full
    have[1] |= payload
    if payload and not full:
        have[0] = True


def certify(archive, s, u, path_mode="tile", barrier_mode="mincut"):
    """Untrusted server: produce a critical-level certificate for cells s, u."""
    grid = Grid(archive)
    C = grid.cols
    sv, uv = s[0] * C + s[1], u[0] * C + u[1]
    B, parent = critical_level(grid, sv, uv)
    needs = {}
    cert = Certificate(s, u, B, [])
    leaves = archive.leaves
    if B is not NEG_INF:
        path = PATHS[path_mode](grid, sv, uv, B, parent)
        cert.path = [grid.rc(v) for v in path]
        for v in path:
            t = grid.tile(v)
            _need(archive, needs, t, mask=True, payload=leaves[t].minimum < B)
    endpoint = None
    for e in (sv, uv):
        if not grid.valid[e] or (B is not NEG_INF and grid.x[e] <= B):
            endpoint = e
            break
    if endpoint is not None:
        cert.blocked = grid.rc(endpoint)
        t = grid.tile(endpoint)
        if not grid.valid[endpoint]:
            _need(archive, needs, t, mask=True)
        else:
            _need(archive, needs, t, mask=True, payload=leaves[t].maximum > B)
    else:
        mode = "component" if B is NEG_INF else barrier_mode
        for r, c, d, tag in BARRIERS[mode](grid, sv, uv, B):
            key = canonical(grid, r, c, d)
            if tag is None:
                cert.barrier.append(key + ("x",))
                continue
            # tag cell is the neighbour across the edge from (r, c)
            cert.barrier.append(key + ("a" if key[:2] != (r, c) else "b",))
            t = grid.tile(tag)
            if not grid.valid[tag]:
                _need(archive, needs, t, mask=True)
            else:
                _need(archive, needs, t, mask=True, payload=leaves[t].maximum > B)
    for t, (mask, payload) in needs.items():
        cert.evidence[t] = Evidence(leaves[t], archive.proof(t),
                                    archive.mask_bytes[t] if mask else None,
                                    archive.payloads[t] if payload else None)
    return cert


class Reject(Exception):
    pass


class Checker:
    """Client side. Knows only (root, shape, side)."""

    def __init__(self, root, shape, side):
        self.root = root
        self.layout = Layout(shape, side)
        self.rows, self.cols = shape

    def _load(self, cert):
        tiles = {}
        for t, ev in cert.evidence.items():
            if ev.leaf.index != t or not 0 <= t < self.layout.count:
                raise Reject("leaf index")
            if root_from_path(ev.leaf.digest(), t, ev.path) != self.root:
                raise Reject("merkle path")
            mask = values = None
            if ev.mask is not None:
                if sha(ev.mask) != ev.leaf.mask_hash:
                    raise Reject("mask hash")
                mask = decode_mask(ev.mask, self.layout, t)
            if ev.payload is not None:
                if sha(ev.payload) != ev.leaf.payload_hash:
                    raise Reject("payload hash")
                values = decode_payload(ev.payload, self.layout, t)
            tiles[t] = (ev.leaf, mask, values)
        return tiles

    def _cell(self, tiles, r, c):
        if not (0 <= r < self.rows and 0 <= c < self.cols):
            raise Reject("cell outside grid")
        t = self.layout.tile_of((r, c))
        if t not in tiles:
            raise Reject("missing evidence")
        leaf, mask, values = tiles[t]
        r0, _, c0, _ = self.layout.bounds(t)
        if leaf.valid_count == self.layout.cells(t):
            valid = True
        elif leaf.valid_count == 0:
            valid = False
        elif mask is None:
            valid = None  # unknown
        else:
            valid = bool(mask[r - r0, c - c0])
        if values is not None and valid:
            exact = int(values[r - r0, c - c0])
            return valid, exact, exact
        return valid, leaf.minimum, leaf.maximum

    def _low(self, tiles, r, c, B):
        valid, low, high = self._cell(tiles, r, c)
        if valid is False:
            return True
        if valid is None or B is NEG_INF:
            return False
        return high <= B

    def check(self, cert):
        """Return the certified critical level B (None = -inf) or raise Reject."""
        tiles = self._load(cert)
        B = cert.B
        if B is not NEG_INF:
            path = cert.path
            if not path or tuple(path[0]) != tuple(cert.s) or tuple(path[-1]) != tuple(cert.u):
                raise Reject("path endpoints")
            for a, b in zip(path, path[1:]):
                if abs(a[0] - b[0]) + abs(a[1] - b[1]) != 1:
                    raise Reject("path step")
            for r, c in path:
                valid, low, _ = self._cell(tiles, r, c)
                if valid is not True or low < B:
                    raise Reject("path cell below B")
        elif cert.path:
            raise Reject("path with B = -inf")
        if cert.blocked is not None:
            if tuple(cert.blocked) not in (tuple(cert.s), tuple(cert.u)):
                raise Reject("blocked cell is not an endpoint")
            if not self._low(tiles, *cert.blocked, B):
                raise Reject("blocked endpoint not low")
            return B
        self._check_barrier(tiles, cert, B)
        return B

    def _segment(self, r, c, d):
        """Primal edge (r, c, d) -> dual lattice segment between corner points."""
        return {"U": ((r, c), (r, c + 1)), "D": ((r + 1, c), (r + 1, c + 1)),
                "L": ((r, c), (r + 1, c)), "R": ((r, c + 1), (r + 1, c + 1))}[d]

    def _check_barrier(self, tiles, cert, B):
        if not cert.barrier:
            raise Reject("empty barrier")
        seen, degree = set(), {}
        for r, c, d, tag in cert.barrier:
            if not (0 <= r < self.rows and 0 <= c < self.cols) or d not in STEP:
                raise Reject("bad edge")
            dr, dc = STEP[d]
            rr, cc = r + dr, c + dc
            interior = 0 <= rr < self.rows and 0 <= cc < self.cols
            if interior and d not in ("R", "D"):
                raise Reject("non-canonical edge")
            if (r, c, d) in seen:
                raise Reject("duplicate edge")
            seen.add((r, c, d))
            if tag == "x":
                if interior:
                    raise Reject("exterior tag on interior edge")
            else:
                cell = (r, c) if tag == "a" else (rr, cc)
                if not interior or tag not in ("a", "b") or not self._low(tiles, *cell, B):
                    raise Reject("barrier tag not low")
            for corner in self._segment(r, c, d):
                degree[corner] = degree.get(corner, 0) ^ 1
        if any(degree.values()):
            raise Reject("barrier is not a closed dual subgraph")
        crossings = 0
        (r1, c1), (r2, c2) = cert.s, cert.u
        step = 1 if c2 >= c1 else -1
        for c in range(c1, c2, step):
            crossings += (r1, min(c, c + step), "R") in seen
        step = 1 if r2 >= r1 else -1
        for r in range(r1, r2, step):
            crossings += (min(r, r + step), c2, "D") in seen
        if crossings % 2 == 0:
            raise Reject("barrier does not separate the endpoints")
