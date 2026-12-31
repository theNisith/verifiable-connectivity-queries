# Native engine (C++17, no dependencies)

`vcl_native.cpp` commits up to four raster layers as an authenticated min/max Merkle quadtree (SHA-256 in `sha256.h`). For a field that the client defines at query time, it proves the critical level B of two cells with a block corridor plus a separation witness (an endpoint block or a minimum parity ring), serializes the certificate, and verifies it from the manifest alone. `krt_baseline.cpp` is the owner-precomputed rival: a Kruskal merge-tree ordering with Merkle-authenticated range-minimum proofs for one field.

## Build

```
g++ -O2 -std=c++17 -o vcl_native vcl_native.cpp         # or clang++
g++ -O2 -std=c++17 -o krt_baseline krt_baseline.cpp
cl /O2 /std:c++17 /EHsc vcl_native.cpp                     # MSVC: no __int128, so the 64-bit fallback is used
```

The exact ring geometry uses 128-bit integers where the compiler has them and 64-bit integers otherwise (or with `-DVCL_NO_INT128`). Both are exact for grids up to 65,536 cells a side, which the loader enforces.

`per_layer_trees.cpp` is a design alternative used only for a comparison (Section S7 of the supplementary results): one Merkle quadtree per layer instead of one joint tree. It includes `vcl_native.cpp` unchanged.

```
g++ -O2 -std=c++17 -o per_layer_trees per_layer_trees.cpp
```

## Commands

```
vcl_native bench  <rows> <cols> <b> <cell|tile|block|cap> <field> <pairs.txt> <layer.i16>...
vcl_native prove  <rows> <cols> <b> <cap> <field> sr sc ur uc <manifest.out> <cert.out> <layer.i16>...
vcl_native verify <manifest> <cert> <field> sr sc ur uc          # prints "ACCEPT B" or "REJECT reason"
krt_baseline      <rows> <cols> <q> <pairs.txt> <field.i16>
per_layer_trees   <rows> <cols> <b> <field> <pairs.txt> <flips> <layer.i16>...
```

- `b`: bucket level (leaves hold 2^b × 2^b raw values per layer). `cap`: the largest block level used (`cell` = 0, `tile` = b, `block` = L), so one code path gives all three formats.
- `field`: `w1,w2,...[;offset[;mask]]`, for example `1` (first layer), `1,-1` (layer 1 minus layer 2), `-1` (negated layer), or `1,-1,0;7;2` (layer 1 minus layer 2 plus 7, only where layer 3, index 2, is positive).
- Supported domain: `|offset| + 32768 * sum |w_k| < 2^31 - 2` (the mask layer is a gate only: its weight is forced to 0), so every field value and interval bound is an exact 32-bit integer; specifications outside it are rejected by both prover and verifier. A field can only combine committed layers.
- Layers: raw little-endian int16, VOID = -32768 (`../tools/to_i16.py` converts SRTM HGT and OISST NetCDF).
- `VCL_DUMP=<file>` with `prove` writes the corridor and ring block lists as JSON (used for the paper's certificate figure).
- `bench` prints one JSON header (build times, storage) and one JSON line per query (B, witness kind, sizes, bytes, prove and verify times, verification result).

## Tests and benchmarks

- `python -m unittest tests.test_native_forgeries -v`: builds `forgeries.cpp`, which includes `vcl_native.cpp` unchanged and shows its verifier deliberate forgeries, and offers real certificates for the wrong day and level. `forgeries 1000 1` writes `paper/query-time-connectivity/data/forgeries.txt`. The test also shows forged certificates to a second verifier in Python (`tools/independent_verifier.py`, `tools/forge_native.py`), which shares no code with `vcl_native.cpp`; `forge_native.py <vcl_native> <seed> 40` with seeds 1 to 4 gives `second_verifier.txt`.
- `python -m unittest tests.test_native -v` (from `experiments/verifiable_critical_level`): oracle agreement for all formats and query-time fields, every pair and threshold on tiny grids, byte flips, B±1 claims and replayed certificates. `VCL_EXE=<binary>` tests a prebuilt binary, for example an MSVC build.
- `python tools/run_native_bench.py rows cols n_pairs out.jsonl seed min_dist|auto field layers...` (env `VCL_BUCKETS`, `VCL_FORMATS`, `VCL_PAIRS`).
- `python tools/run_scaling.py <tile.hgt.gz> <out_dir> n_pairs seed [strides]` and `python tools/analyse_heatwave.py ...` produce the paper's data in `paper/query-time-connectivity/data/`.
- Ring roots (optional): `VCL_RING_ROOTS=path` starts the ring search only from the maximal low blocks that contain widest-path cells at exactly B (Corollary 1 of the paper). Rings have the same number of blocks; ties may be broken differently. All results in the paper use the default unless stated.
- Planar ring search (optional): with `VCL_RING_BUDGET=1` either ring search hands over to `ring_planar.h` after as many edge scans as the padded grid has cells, which bounds the worst case at O(V log V) (Corollary 2, proof in Section S10 of the supplementary results). Since version 87 of the article, each call releases its search and split arrays before it recurses, so the memory stays O(V); before, it could grow as O(V log n). The rings are the same. `0` hands over at once; unset or negative never. The method is Reif's divide and conquer for planar minimum cuts. On our development map it is slower than the search of Corollary 1 on every ring query, and it needs more memory (up to about 2.6 times on the hard grids), so it is off by default, and certificates are then byte-identical to those of earlier versions. `ring_search.cpp` compares the three searches; `python tools/run_ring_search.py` repeats the runs of Section S10.
