# Rebuilding the 2015 development layers

The heatwave development workload (MUR SST, 15 August 2015) uses two int16 layers, `sst_20150815.i16` and
`p90_0815.i16` (1799 x 3600 cells, little-endian, row-major, VOID = -32768). Rebuild them from the public MUR
Zarr store with the scripts in `experiments/verifiable_critical_level/tools/data/`:

    python tools/data/mur_fetch.py  work15 7 1 2015-08-15
    python tools/data/mur_layers.py work15 7 1 2015-08-15 layers p90

## NumPy version

The percentile layer depends on the NumPy version. The NumPy version of the original pipeline was not
recorded. With NumPy 2.4.6 the rebuild reproduces the layers and the commitment root used in the paper exactly:

| File | SHA-256 |
|---|---|
| `sst_20150815.i16` | `bb6fc00d238c4c3a8582e4167976715d94f975674710256da8aaea537c0381d4` |
| `p90_0815.i16` | `e91e2754dd3d66d0482d4939d94e23e725c48070d763c86a07d67d5451025a71` |

Commitment root (field `1,-1`, bucket level b = 3): `b6689d710a0fdfaad47c7c1908b32b26dd8101a161fbc28e7757acbbc7f33a9f`.

With NumPy 2.3.5, 25,286 of the 3,487,891 valid percentile cells (0.72%) differ by one stored unit (0.001 K),
the root changes, and 38 of the 200 development levels rise by one unit. The method is unaffected; only the
input raster differs.

`tools/data/mur_season.py` (Section VI-F of the paper) computes the same percentile but rounds in integer arithmetic.
For 15 August 2015 it gives both files above, byte for byte, with NumPy 2.2.6, 2.3.5, 2.4.6, and 2.5.5:

    python tools/data/mur_season.py fetch season15 7 1 2015-08-15 2015-08-15
    python tools/data/mur_season.py build season15 7 1 2015-08-15 layers15

## Added after the archived release

- `data/heatwave_dev200_tile.jsonl` (+ `.pairs.txt`): block and tile certificates on the 200 development pairs
  (b = 3, same commitment), from `tools/run_native_bench.py` with `VCL_PAIRS=data/heatwave_dev200_pairs.txt`,
  `VCL_BUCKETS=3`, `VCL_FORMATS=block,tile`. Bytes and levels are deterministic; timings depend on the machine.
- `data/heatwave_dev_repeat_timing.jsonl`: six repeat timings of all 230 development queries (block, b = 3) on a
  4-core Intel Xeon cloud VM (15 GB, Ubuntu 24.04, g++ 13.3 -O2). Run 1 overlapped another job; the paper
  summarizes runs 2-6.
- `tests/test_native_edge.py`: targeted edge-case tests of the unchanged engine (Table S1 of the supplementary results).
- `preregistration/larger_window_2015.md` (plan and record), `tools/data/mur_window.py`, `tools/run_larger_window.py`
  and `data/larger_window/`: the larger-window test (Table 3 of the paper).
- `preregistration/published_claim_2014.md` (plan and record), `tools/data/mur_season.py`, `tools/run_published_claim.py`,
  `tools/pack_published_claim.py`, `tools/verify_published_claim.py`, `tools/endpoint_bounds.py` and
  `data/published_claim/`: the test of a published claim (Section VI-F of the paper).
