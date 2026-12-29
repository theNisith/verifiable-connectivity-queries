# Added test: larger windows of the 2015 heatwave day

Written on 23 December 2026, after the paper's other results, and committed before any query was run on the new
windows. This is an added, post hoc test. It is not part of the pre-registered 2012 held-out run
(`heldout_heatwave_2012.md`) and does not touch its data.

**Question.** The paper's MUR window downloads in about 1.4 s at 50 Mbit/s. How do certificate size, proving time,
verification time, memory and download size change as the window covers more area at the same resolution?

**Feasibility.** Checked only on a synthetic field of the largest size (14,392 x 14,400, two layers, three queries):
5.0 GB peak memory, 9 to 37 s per proof.

## Fixed before the run

- Data: MUR SST v4.1, target day 2015-08-15, and its 90th percentile over the same 5-day chunk in 2003-2019 without
  2015 (80 samples), built by the existing `mur_fetch.py` and `mur_layers.py`. Field SST - P90 (`1,-1`).
- Nested windows of whole source chunks (lat chunks, south to north; lon chunks, west to east; the largest two cross
  the 180th meridian). All contain the paper's development window A:

| Window | Lat chunks | Lon chunks | Cells | Padded side |
|---|---|---|---|---|
| A | 7 | 1 | 1,799 x 3,600 (6.5 M) | 4,096 |
| B | 6-7 | 0-1 | 3,598 x 7,200 (25.9 M) | 8,192 |
| C | 4-7 | 8, 9, 0, 1 | 7,196 x 14,400 (103.6 M) | 16,384 |
| D | 1-8 | 8, 9, 0, 1 | 14,392 x 14,400 (207.2 M) | 16,384 |

- Engine: unchanged `native/vcl_native.cpp`, `g++ -O2`, block format, b = 3, default prover, one process at a time on
  the 4-core, 15 GB Linux machine type used in the paper.
- Queries, main set: 50 pairs per window, seed 20151, drawn as in `run_native_bench.py` (uniform random cells valid in
  both layers, Manhattan distance at least a third of the shorter side).
- Queries, fixed set: the 50 pairs of window A, at the same places, also run in window D. This separates the effect of
  a larger map from the effect of longer distances.
- Measures per window: median and 95th percentile of certificate bytes, proving time and verification time; share of
  ring queries; peak memory of the whole process; owner build time and hash storage; compressed size of both layers
  (Blosc LZ4, level 5, byte shuffle, as in the paper). Also a stronger download baseline, the smaller of the LZ4 size
  and Blosc Zstd level 9 with bit shuffle, and the bounding box of s and u (zlib 6). Transfer time at 50 Mbit/s.
- Ratios are medians of per-query ratios. 95% intervals: percentile bootstrap over queries, 10,000 resamples, seed 1.
- Correctness: every certificate must verify, and every level must equal an independent computation that labels
  4-connected components with SciPy at t = B and at t > B on the unpadded window.

## Reporting

Main numbers: the median certificate, the median download-to-certificate ratio and the proving times on window D, and
the growth of each from A to D. All windows and all queries are reported, including failures, whichever way the result
goes. No query, seed, window or setting is changed after looking at results; if something must be rerun, the reason is
recorded below.

## Deviations

- The fixed set in window D was stopped partway by the two-hour limit of the cloud job, not by the engine. Its partial
  output was discarded unread and that set was started again from its first query with the same pairs and settings.
  Windows A to D had already finished.

## Follow-up decided after the main results (23 December 2026)

On window D the 95th-percentile proving time was 275 s, almost all of it in ring searches. The same 50 pairs are run
once more with the prover option that already exists for this case (`VCL_RING_ROOTS=path`, Corollary 1 of the paper),
to see how much of that tail it removes. The main numbers stay those of the default prover. This run is reported
whichever way it goes.
