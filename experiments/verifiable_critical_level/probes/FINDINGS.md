# Block-certificate feasibility probes (15 Dec 2026, development only)

## Real data, exact bytes: `real_bytes_probe.cpp` (current evidence)
Run from the repo root (needs VS 2019+ C++ tools and `netCDF4` in `.venv`):
`.venv\Scripts\python.exe experiments\verifiable_critical_level\probes\run_real_bytes.py 20 4,8,16,32 --packed`, then `compare_best.py` on the saved output.
Full tables: `real_bytes_raw_tiles.txt`, `real_bytes_packed_tiles.txt`.

- Block certificate vs the best compressed tile certificate: ratio 0.26–0.93, median of 16 cases 0.54. Rugged Dolomites at 256² gains least.
- **G-ring-2 (≤ 0.2× cell-level) failed.** The "≈50×" below counts units, not bytes; do not quote it.
- Block size grows 1.09–1.59× per resolution doubling, tile size 1.33–2.02× (queries differ per resolution).
- 83–97% of random pairs are decided by an endpoint's own value and need no ring.
- The ring search is capped at 48 sources (heuristic). The client check never failed.

## Earlier synthetic probes (unit counts only)

Synthetic 1/f² fields (`hierarchical_probe.field`). Pairs are far apart, and B is the widest-path level. These are **not paper evidence**: there is no real data yet and the pairs are few. They decide whether plan v2 is worth building.
`ring_probe.py` and `ring_multi_probe.py` need SciPy (`csgraph`). Add `scipy` to the project venv before running them.

## Corridor (connected part): `hierarchical_probe.py`
| Grid | Widest path, cells (median) | BFS corridor, maximal blocks (median) | Ratio |
|---|---:|---:|---:|
| 256² | 409 | 8 | 0.020 |
| 512² | 641 | 12 | 0.017 |

## Ring (disconnected part): `ring_multi_probe.py`
The minimum odd-crossing cycle in the 8-adjacency graph of low blocks (max ≤ B) plus an exterior node, computed exactly by BFS in the parity-doubled graph. The same code with cell-level blocks gives the cell baseline, which is the minimum cell ring found the same way.
Sanity check: at level B−1, where the pair is connected, no ring was ever found (0 false rings).

| Grid | Distinct saddles | Min cell ring (median) | Min block ring (median) | Median ratio (p25–p75) |
|---|---:|---:|---:|---:|
| 256² (8 fields × 3) | 24 | 93 | 16 | 0.176 (0.122–0.422) |
| 512² (5 fields × 3) | 14 | 86 | 14 | 0.285 (0.062–0.763) |

- Large rings shrink 10–25×. Small rings (≤ 20 cells, a tight saddle) barely shrink, because near the saddle the blocks are necessarily single cells.
- **Block ring size stays flat (about 14–22 blocks) from 256² to 512².** That is the resolution-independence effect. The cell-ratio gate is a weak metric when the cell ring is already tiny.
- In 52 of 62 random pairs on one field, B equalled an endpoint value. Those use a blocked-endpoint witness (one cell), so no ring is needed.

## Gate G-ring: supervisor decision
- As written (median ratio ≤ 0.2): **passed at 256², failed at 512² (0.285)**. Reported as is.
- The gate is replaced, *before* any real-data run, by end-to-end gates on what matters to the client. Both the old and new gates will be reported in the paper's development section.
  - **G-ring-2:** median total certificate bytes (corridor + ring + Merkle paths) ≤ 0.2× the cell-level certificate bytes.
  - **G-scale:** the block certificate's median size grows by ≤ 1.5× when resolution doubles (log-log slope ≤ 0.6), against about 2× for cell certificates.
- Combined units on these probes: corridor + ring ≈ 25 blocks against path + ring ≈ 500 cells, a ratio of about 0.05.

## Real-data probe: `real_probe.py` (15 Dec 2026, development data only)

Same corridor and ring code on real int16 rasters. Data: SRTM-derived 1 arc-second HGT tiles from the public AWS terrain tiles (N36W113 Grand Canyon, N46E012 Dolomites; crop at rows/cols 1288) and NOAA OISST v2.1 daily SST (15 Jan 2025 Gulf Stream crop, 15 Sep 2025 Benguela crop). Land/void cells are masked (never active, always usable in a ring). Pairs: 8 random far-apart valid cells per grid whose B is not an endpoint value (seed 1). None of these grids or dates may be used in the sealed held-out set.

### Correction: the first byte model flattered us
The first run (`merkle_bytes`) gave the cell certificate a Merkle tree with **one cell per leaf**, so every revealed cell paid for 32-byte sibling hashes. No sensible engineer would ship that, so it was a weak baseline. Those ratios (0.06–0.15) are **withdrawn**; they are kept in the script output as `old` for the record.

### Fair byte model (`fair_bytes.py`)
- Tree leaves are k×k buckets of raw int16 values. Bucket hash = H(min, max, H(raw)); internal hash = H(min, max, H(4 children)).
- A revealed cell or small block costs its whole bucket in raw form (2·k² B). A revealed summary node costs 6 B + a 32-B digest. Every sibling hash the client cannot derive costs 32 B; shared paths are counted once.
- **Each format gets its own best k** in {1, 2, 4, 8, 16, 32}. The cell certificate always chose k = 4 and the block certificate k = 8.
- Values are not compressed. Packing raw buckets would help the cell certificate most, so the paper must use a packed format for both. A packed-tile check run on the device, over mixed query types including endpoint-decided ones, gave a median ratio of 0.54.

| Data | Crop (same area where repeated) | Median bytes, cell → block | **Median ratio (range)** |
|---|---|---|---:|
| Grand Canyon | 256², stride 4 | 7,184 → 2,585 | **0.43** (0.21–0.66) |
| Grand Canyon | 512², stride 2 | 17,888 → 3,677 | **0.21** (0.12–0.48) |
| Dolomites | 256², stride 4 | 9,920 → 4,202 | **0.33** (0.24–0.43) |
| Dolomites | 512², stride 2 | 17,696 → 3,935 | **0.19** (0.15–0.26) |
| Dolomites | 1024², stride 1 (full SRTM resolution) | 36,128 → 4,805 | **0.13** (0.09–0.15) |
| Gulf Stream SST | 256², native 0.25° | 4,832 → 1,856 | **0.40** (0.29–0.60) |
| Benguela SST | 256², native 0.25° | 5,744 → 2,519 | **0.40** (0.30–0.67) |

**What this shows**
- **Resolution independence holds under the fair model.** On the Dolomites, block bytes stay flat (4.2 K → 3.9 K → 4.8 K) while cell bytes double with each doubling of resolution (9.9 K → 17.7 K → 36.1 K). The gain grows from 3× to 5× to 8×.
- **G-ring-2 (≤ 0.2×) fails at 256² and passes from 512² up.** The gain is small on coarse grids such as 0.25° SST. It is a high-resolution method, and the paper must say so. Real users of connected-inundation maps work with 1–10 m lidar DEMs, where the effect should be largest; this is the next thing to test.
- **G-scale (block bytes ≤ 1.5× per doubling): passes** (×0.94 and ×1.22 on the Dolomites, ×1.42 on the Grand Canyon).
- Limits: 8 pairs per grid, Python only, an analytic byte model rather than serialised certificates, no timing claims.

## Shared test against the strongest tile format: `shared_test_probe.py` (15 Dec 2026)

A review of the fair model above found that its baseline still always sent raw values, while our own earlier **tile format** may send a 38-byte summary for any tile that is entirely above or below B. This test gives the tile format that option, lets its paths and rings be chosen on tile-capped blocks, and gives each format its best tile/bucket size (1–32) per query. It also adds **endpoint-decided queries** (B equals an endpoint value, so the disconnection witness is one cell); on random pairs these are the large majority (83–97% on the device run).

Dolomites, same area and seed, 8 + 8 pairs per grid (one 1024² ring pair did not finish):

| Resolution | Ring queries: tile → block bytes (median) | Ring ratio (range) | Endpoint queries: ratio (range) |
|---|---|---:|---:|
| 256², stride 4 | 5,849 → 4,202 | **0.55** (0.34–0.75) | **0.53** (0.33–0.93) |
| 512², stride 2 | 9,248 → 3,935 | **0.40** (0.29–0.53) | **0.34** (0.22–0.80) |
| 1024², stride 1 (30 m) | 16,874 → 5,498 (n = 7) | **0.26** (0.22–0.40) | **0.24** (0.14–0.52) |

- **Against the strongest earlier format, the gain is 1.8× at 256², 2.5× at 512² and about 4× at full 30 m resolution.** This supersedes the 3× → 5× → 8× figures above, which were against a weaker baseline.
- The trend still holds: block bytes stay near 4–5 K while tile-format bytes roughly double per resolution doubling.
- The device-side packed-tile probe measured 0.53–0.59 at 1024². Remaining differences: it packs raw values (helping the tile format more), and its path and ring searches are heuristic. **One shared, serialised implementation (Phase B) settles the number**; until then, quote 2–4×.
- **Optimality wording:** BFS and the parity ring minimise the **number of blocks**, not bytes. The paper must say exactly that.

## Native engine and the owner-precomputed rival (15 Dec 2026)

- **Native C++ engine, real serialised certificates** (Dolomites 1024², bucket 8×8, two ring queries): block 13.8 KB, tile format 45.6–51.1 KB, cell format 96–105 KB. Block/tile 0.27–0.30, close to the Python estimate (0.26). The device-side engine measured 0.56–0.62 against its own tile format, which picks tiles more cleverly; the two tile baselines still need reconciling.
- **Owner-precomputed connectivity ordering** (device-side measurement, layout-calculated): if the owner precomputes a merge-tree ordering, a critical level is a range minimum over one authenticated array, and the proof is about **1.7–2.6 KB at every size from 256² to 2048²**, built in 0.25 s for 4 M cells. Our block certificates are 0.5–5.5× that size. **For fixed single-field threshold queries, the precomputed ordering wins on proof size.** An analytic check agrees: two O(log N) Merkle paths for the range minimum plus two for the cell positions is about 2.7 KB at 1 M cells.

## Ad-hoc derived fields: `derived_probe.py` (15 Dec 2026)

Where the owner cannot precompute, the question is a field defined at query time, f = A − C, over two authenticated layers. Blocks use interval bounds (lo = min A − max C for corridors, hi = max A − min C for rings), so the owner publishes only generic per-layer min/max trees. Test: OISST 15 Sep 2025 minus 15 Jan 2025, Gulf Stream crop, 256², 8 ring queries.

| Certificate | Median bytes |
|---|---:|
| Block certificate if the owner had precomputed f exactly | 2,716 |
| **Ad-hoc block certificate from the two layers (interval bounds)** | **3,905** (1.37× the exact one) |
| Two-layer cell certificate | 6,388 |

The interval bounds cost only about 37% extra, and the result stays near the precomputed rival's 2–3 KB while answering a question that rival cannot answer without the owner first computing f. Coarse grid, 8 queries; to be repeated at high resolution and with real derived fields (flood depth = water level − DEM, heatwave = SST − climatology).
