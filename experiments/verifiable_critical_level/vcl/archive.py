"""Tiled raster archive with a Merkle commitment over per-tile leaves.

Leaf i = H("leaf" | i | min | max | valid_count | H(mask_i) | H(payload_i)).
min/max are over valid cells; an all-masked tile stores min=+32767, max=-32768.
"""

import hashlib
import struct
import zlib
from dataclasses import dataclass

import numpy as np

LEAF = struct.Struct("<IhhI")
EMPTY_MIN, EMPTY_MAX = 32767, -32768


def sha(*parts):
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part)
    return digest.digest()


@dataclass(frozen=True)
class LeafFields:
    index: int
    minimum: int
    maximum: int
    valid_count: int
    mask_hash: bytes
    payload_hash: bytes

    def digest(self):
        head = LEAF.pack(self.index, self.minimum, self.maximum, self.valid_count)
        return sha(b"leaf", head, self.mask_hash, self.payload_hash)

    def size(self):
        return LEAF.size + 64


class Layout:
    def __init__(self, shape, side):
        self.shape = tuple(shape)
        self.side = side
        self.tile_rows = -(-shape[0] // side)
        self.tile_cols = -(-shape[1] // side)
        self.count = self.tile_rows * self.tile_cols

    def tile_of(self, cell):
        r, c = cell
        return (r // self.side) * self.tile_cols + c // self.side

    def bounds(self, tile):
        tr, tc = divmod(tile, self.tile_cols)
        r0, c0 = tr * self.side, tc * self.side
        return r0, min(r0 + self.side, self.shape[0]), c0, min(c0 + self.side, self.shape[1])

    def cells(self, tile):
        r0, r1, c0, c1 = self.bounds(tile)
        return (r1 - r0) * (c1 - c0)


def merkle_levels(leaves):
    levels = [list(leaves)]
    while len(levels[-1]) > 1:
        level = levels[-1]
        if len(level) % 2:
            level = level + [level[-1]]
        levels.append([sha(b"node", level[i], level[i + 1]) for i in range(0, len(level), 2)])
    return levels


def auth_path(levels, index):
    path = []
    for level in levels[:-1]:
        sibling = index ^ 1
        path.append(level[sibling] if sibling < len(level) else level[index])
        index //= 2
    return path


def root_from_path(leaf_digest, index, path):
    node = leaf_digest
    for sibling in path:
        node = sha(b"node", sibling, node) if index & 1 else sha(b"node", node, sibling)
        index //= 2
    return node


class Archive:
    """Owner/server-side archive. The client keeps only `root`, `shape` and `side`."""

    def __init__(self, values, mask, side):
        values = np.asarray(values, dtype=np.int16)
        mask = np.asarray(mask, dtype=bool)  # True = valid
        if values.shape != mask.shape:
            raise ValueError("values and mask differ in shape")
        self.values, self.mask = values, mask
        self.layout = Layout(values.shape, side)
        self.payloads, self.mask_bytes, self.leaves = [], [], []
        for tile in range(self.layout.count):
            r0, r1, c0, c1 = self.layout.bounds(tile)
            block, valid = values[r0:r1, c0:c1], mask[r0:r1, c0:c1]
            payload = zlib.compress(np.ascontiguousarray(block).astype("<i2").tobytes(), 6)
            packed = zlib.compress(np.packbits(valid, axis=None).tobytes(), 6)
            count = int(valid.sum())
            low = int(block[valid].min()) if count else EMPTY_MIN
            high = int(block[valid].max()) if count else EMPTY_MAX
            self.payloads.append(payload)
            self.mask_bytes.append(packed)
            self.leaves.append(LeafFields(tile, low, high, count, sha(packed), sha(payload)))
        self.levels = merkle_levels([leaf.digest() for leaf in self.leaves])
        self.root = self.levels[-1][0]

    def proof(self, tile):
        return auth_path(self.levels, tile)


def decode_payload(payload, layout, tile):
    r0, r1, c0, c1 = layout.bounds(tile)
    raw = np.frombuffer(zlib.decompress(payload), dtype="<i2")
    return raw.reshape(r1 - r0, c1 - c0).astype(np.int32)


def decode_mask(packed, layout, tile):
    r0, r1, c0, c1 = layout.bounds(tile)
    bits = np.unpackbits(np.frombuffer(zlib.decompress(packed), dtype=np.uint8))
    return bits[: (r1 - r0) * (c1 - c0)].reshape(r1 - r0, c1 - c0).astype(bool)
