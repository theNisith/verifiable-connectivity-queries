# Pre-registration: held-out heatwave run (written 15 Dec 2026, before any held-out result was computed)

**Status when this file was committed:** the held-out MUR chunks were downloaded, but no climatology, certificate or baseline was computed on them. Development used only the 2015 NE Pacific case (`paper/query-time-connectivity/data/heatwave_dev.json`) and SRTM/OISST probes.

## Data (fixed)
- MUR SST v4.1 Zarr (`s3://mur-sst/zarr-v1`, `analysed_sst`), chunk lat 7 / lon 3 (about 36–54° N, 72–36° W), target day **2012-07-15** (time index 3697), the 2012 NW Atlantic heatwave.
- Climatology layer: per-cell 90th percentile over the same 5-day chunk in each year 2003–2019 except 2012 (80 samples), rounded to the native int16 units, void where the target day is void. Both layers flipped north-up.
- Field: SST − P90 (`"1,-1"`), two layers, as in development.

## Queries (fixed)
30 random pairs, `tools/run_native_bench.py` with seed **2012**, minimum Manhattan distance `auto` (one third of the shorter side), valid in both layers. Bucket levels {3, 4, 5}, block format; the best bucket per query is reported. The same pairs run on the precomputed field (exact) and on `krt_baseline` with q = 4.

## Pass rules (all must hold; set from the development run, no changes after results)
| # | Rule | Development value |
|---|---|---|
| H1 | Every certificate verifies, and every critical level equals the one from the independent precomputed-ordering code | 30/30, 0 disagreements |
| H2 | Median per-query bytes, query-time certificate ÷ exact precomputed-field certificate ≤ **2.5** | 1.82 |
| H3 | Median per-query bytes, query-time certificate ÷ precomputed-ordering proof ≤ **8** | 4.76 |
| H4 | Median ratio of downloading both layers (Blosc-LZ4, as stored) to the query-time certificate ≥ **100** | 680 |
| H5 | Verification p95 ≤ **5 ms** | 0.58 ms |

## Reporting
All five results are reported in the paper whether they pass or fail. The run is executed once; no parameter is changed after it.

## Execution log
- 15 Dec 2026: the first climatology build accidentally included the target-year chunk (85 samples instead of 80) because a file filter still named the development chunk. It was caught from the printed sample count before any certificate or baseline was computed, fixed to exclude 2012 as specified above, and rebuilt (80 samples). No result was seen before the fix.
- 15 Dec 2026, run once (05:00 UTC): exact-field run, query-time run (b = 3, 4, 5, block format) and the precomputed ordering (q = 4), then `tools/analyse_heatwave.py`. Outputs are in `paper/query-time-connectivity/data/heatwave_heldout*.{json,jsonl}`.

## Result
| # | Held-out value | Pass? |
|---|---|---|
| H1 | 30/30 verified and equal to the ordering | pass |
| H2 | 1.91 | pass |
| H3 | 3.88 | pass |
| H4 | 1,287 | pass |
| H5 | 0.53 ms | pass |

All five rules passed. Not covered by a rule and reported in the paper: prover p95 was 46.3 s (development 15.4 s), all of it in ring searches.
