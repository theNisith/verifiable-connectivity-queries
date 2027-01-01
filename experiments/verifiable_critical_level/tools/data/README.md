# Data preparation and reproduction

All inputs are public. Rasters are raw little-endian int16, row-major, north up, `VOID = -32768`.

## MUR SST (heatwave workloads)

Source: MUR SST v4.1 Zarr store `s3://mur-sst/zarr-v1` (read over HTTPS, no account needed). `analysed_sst`
is stored in chunks of 5 days x 1799 x 3600 cells, int16 in units of 0.001 K as stored (we keep the stored
integers; only differences matter), -32768 for land and missing data. The time axis starts on 2002-06-01.

| Workload | Target day | Lat chunk | Lon chunk | Window |
|---|---|---|---|---|
| Development | 2015-08-15 (index 3 in its chunk) | 7 | 1 | about 35.9-53.9 N, 144.0-108.0 W |
| Held out | 2012-07-15 | 7 | 3 | about 35.9-53.9 N, 72.0-36.0 W |

The climatology uses the chunk holding the same calendar day in each year 2003-2019 except the target year
(16 years x 5 days = 80 samples), per-cell percentile ignoring missing samples, rounded, void where the target is void.

    python tools/data/mur_fetch.py  work15 7 1 2015-08-15
    python tools/data/mur_layers.py work15 7 1 2015-08-15 layers p90 p50 prev   # sst_20150815, p90_0815, p50_0815, sst_20150814
    python tools/data/offshore_mask.py layers/sst_20150815.i16 1799 3600 50 layers/offshore50.i16
    python tools/data/mur_fetch.py  work12 7 3 2012-07-15
    python tools/data/mur_layers.py work12 7 3 2012-07-15 layers p90             # sst_20120715, p90_0715

With NumPy 2.4.6 these scripts reproduce the layers used in the paper byte for byte (see
`paper/query-time-connectivity/REPRODUCE_LAYERS.md`).

## Terrain (scaling and coastal workloads)

Two 1-arc-second tiles of the Terrain Tiles dataset (`https://s3.amazonaws.com/elevation-tiles-prod/skadi/<N..>/<tile>.hgt.gz`):
N46E012 (Dolomites) and N29W091 (south-east Louisiana). The dataset merges several public sources
(https://github.com/tilezen/joerd/blob/master/docs/data-sources.md), among them SRTM, U.S. Geological Survey elevation
models in the United States, and ETOPO1 for sea depths. N29W091 holds negative depths offshore, so it is not a pure SRTM tile.

SHA-256 of the files (fetched on 24 December 2026; they reproduce the commitment roots of the stored results):

    e7b756c2026e98a80c2d1caf405869f7a91be333defeeb49dfa2a1e2b0eac523  N46E012.hgt.gz
    c309f0918ab6b43b72f5e671c885da3e29a9b26b107ce3a24ab82c2b0057c957  N29W091.hgt.gz

    python tools/to_i16.py N29W091.hgt.gz nola.i16 0 0 3600 3600 1
    python tools/data/coastal_pairs.py nola.i16 nola.pairs.txt 30 2026

## Experiments

| Paper | Command |
|---|---|
| Table S1 | `python -m unittest tests.test_native tests.test_native_edge -v` |
| Tables 2 and 4 (heatwave, coastal, held out) | `tools/run_native_bench.py` then `tools/analyse_heatwave.py` |
| Table S2 (scaling) | `tools/run_scaling.py N46E012.hgt.gz out 20 3 8 4 2 1` |
| Table 3 (larger windows) | `tools/data/mur_window.py` then `tools/run_larger_window.py` (see below) |
| Table S3 (multilayer) | `tools/run_multilayer.py 1799 3600 out.json 60 2015 sst_minus_p90="1,-1,0,0" sst_minus_p50="1,0,-1,0" two_climatologies="2,-1,-1,0" offshore_sst_minus_p90="1,-1,0,0;0;3" offshore_two_climatologies="2,-1,-1,0;0;3" -- sst_20150815.i16 p90_0815.i16 p50_0815.i16 offshore50.i16` and `... 60 2016 day_to_day="1,-1" -- sst_20150815.i16 sst_20150814.i16` |
| Table S4 (adversarial) | `tools/run_worstcase.py out.json 256 512 1024 2048` |
| Table 5 (proof systems, whole statement) | `zk_comparison/run.py` then `zk_comparison/analyse.py` (see `zk_comparison/README.md`) |
| Tables 5 and S6 (Groth16 proof of a certificate) | `zk_wrap` (see `zk_wrap/README.md`) |
| Table 2 and Section VI-D (buoy questions) | `tools/run_station_queries.py` (see below) |
| Figs. 1 and 2, Section VI-F (published claim) | `tools/run_published_claim.py` then `tools/pack_published_claim.py` (see below) |
| Section S10 (planar ring search) | `tools/run_ring_search.py` (see below) |
| Table S5, Section S7 (design alternatives), sensitivity checks of Section VI-F | see below |

The per-query results behind every table are in `paper/query-time-connectivity/data/`, and
`paper/query-time-connectivity/gen_numbers.py` turns them into every number, table and figure in the paper.

## Larger windows of the 2015 day (added test)

Plan and record: `preregistration/larger_window_2015.md`. The data step downloads about 20 GB and the largest window
needs about 8 GB of memory and a few hours. Layer SHA-256 digests are in
`paper/query-time-connectivity/data/larger_window/layers.sha256`.

    python tools/data/mur_window.py work layers_window 2015-08-15 4
    python tools/run_larger_window.py layers_window out_window

## MUR season of 2014 (a published claim, Q11, added test)

Plan: `preregistration/published_claim_2014.md`. The run downloads about 11 GB and writes 8 GB of layers: SST, P90, mean, and
standard deviation for each day from 1 June to 31 October 2014. The layers do not depend on the NumPy version. Their
SHA-256 digests and the root of each day are in `paper/query-time-connectivity/data/published_claim/days.csv`. The paper
writes E_1 to E_4 for the category fields that the plan and the data files call H1 to H4.

    python tools/run_published_claim.py work_claim work_claim/out
    python tools/pack_published_claim.py work_claim work_claim/out ../../paper/query-time-connectivity/data/published_claim

The outcome can be checked without any raster, from the 153 stored manifests and certificates of the main pair:

    python tools/verify_published_claim.py
    python tools/endpoint_bounds.py ../../paper/query-time-connectivity/data/published_claim/endpoint_bounds.json

The second command (post hoc) reads what each accepted certificate also proves about the values at the two places.

Fig. 2 uses the layers of 17 and 18 September and the block lists that the prover writes when `VCL_DUMP` is set (stored in
`data/published_claim/figure/`): `python make_fig_certificate.py <layers> 20140917_blocks.json 20140918_blocks.json figures/certificate.pdf`.

## Questions between monitoring buoys (added test)

Plan and record: `preregistration/station_queries_2026.md`. The places come from the active-station list of the National Data Buoy Center
(`data/station_queries/ndbc_activestations_2026-12-29.xml`). The layers are the first and the fourth window of the larger-window test,
named `A_sst.i16`, `A_p90.i16`, `D_sst.i16` and `D_p90.i16`. The steps are `stations`, `S`, `L`, `check` and `summary` (`<stations.xml>` is the station list named above):

    python tools/run_station_queries.py <layers> <stations.xml> ../../paper/query-time-connectivity/data/station_queries <step>

The size of the 550 certificates sent together (`data/station_queries/batch.json`) comes from an added measurement:

    python tools/measure_station_batch.py <layers15>/20150815_sst.i16 <layers15>/20150815_p90.i16 <data>/S_pairs.txt <data>/S_block.jsonl <data>/S_path.jsonl <data>/batch.json

`<layers15>` is the folder written by the `mur_season.py build` command in `REPRODUCE_LAYERS.md`, and `<data>` is `data/station_queries`.

## Planar ring search (Section S10, added last, no plan)

    python tools/run_ring_search.py random ../../paper/query-time-connectivity/data/ring_search
    python tools/run_ring_search.py hard   ../../paper/query-time-connectivity/data/ring_search
    python tools/run_ring_search.py real   ../../paper/query-time-connectivity/data/ring_search dev200 <data>/heatwave_dev200_pairs.txt 1 1799 3600 1,-1 <sst> <p90>
    python tools/run_ring_search.py real   ../../paper/query-time-connectivity/data/ring_search buoys <data>/station_queries/S_pairs.txt 4 1799 3600 1,-1 <sst> <p90>

`<sst>` and `<p90>` are the layers of `REPRODUCE_LAYERS.md`, and `<data>` is `paper/query-time-connectivity/data`. The buoy run uses four
processes at once, so only its ring lengths and scan counts are used, not its times.

## Design alternatives and robustness (Q12 and the sensitivity checks of Q11, added tests)

Plan: `preregistration/design_tests_2026.md`. Results: `paper/query-time-connectivity/data/design_tests/`. The part `oisst` downloads
about 4 GB of daily OISST files (their SHA-256 digests are in `oisst_sources.csv` there) and keeps only a small crop.

    g++ -O2 -std=c++17 -o native/per_layer_trees native/per_layer_trees.cpp
    python tools/run_robustness.py shift ../../paper/query-time-connectivity/data/published_claim threshold_shift.json
    python tools/run_robustness.py oisst work_oisst oisst.json
    python tools/run_robustness.py coarse work_claim/layers ../../paper/query-time-connectivity/data/published_claim wrong_servers.json
    native/per_layer_trees 1799 3600 3 "1,-1" heatwave_dev200_pairs.txt 50 sst_20150815.i16 p90_0815.i16 > trees_dev200.jsonl
    native/krt_baseline 1799 3600 <q> heatwave_dev200_pairs.txt <SST - P90 as int16> > ordering_q<q>.jsonl          # q = 4 to 10
    native/vcl_native bench 1799 3600 <b> block "1,-1" heatwave_dev200_pairs.txt sst_20150815.i16 p90_0815.i16 > ours_b<b>.jsonl    # b = 3 to 6
    python tools/analyse_design_tests.py <dir with these outputs> ../../paper/query-time-connectivity/data design_tests.json

The other `trees_*.jsonl` files use the fields, layers, and pairs of Table S3, and `trees_two_layers_same_pairs.jsonl` uses the pairs of
its first row with only SST and P90 committed.

## NOAA OISST v2.1 (choosing a climatology, Q8)

Daily AVHRR-only files from the Registry of Open Data on AWS
(`https://noaa-cdr-sea-surface-temp-optimum-interpolation-pds.s3.amazonaws.com/data/v2.1/avhrr/YYYYMM/oisst-avhrr-v02r01.YYYYMMDD.nc`):
13-17 March of 1982-2023 and 15 March 2024 (211 files; names, sizes and SHA-256 in
`paper/query-time-connectivity/data/oisst_sources.csv`).

    python tools/data/oisst_baselines.py <dir with the .nc files> layers_oisst
    python tools/baseline_census.py layers_oisst census.json
    python tools/run_baseline_sweep.py layers_oisst sweep.json 60 2028 135 65 196 243

The last four numbers place one extra pair, which the paper no longer reports.
