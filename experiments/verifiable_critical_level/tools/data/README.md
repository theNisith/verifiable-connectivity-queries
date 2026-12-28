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

With NumPy 2.4.6 these scripts reproduce the layers used in the paper byte for byte (see `REPRODUCE_LAYERS.md`).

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
| Table 1 | `python -m unittest tests.test_native -v` (the edge-case tests are in the article's supplementary material) |
| Tables 2, 3 and 6 (heatwave, coastal, held out) | `tools/run_native_bench.py` then `tools/analyse_heatwave.py` |
| Table 4 (scaling) | `tools/run_scaling.py` |
| Table 5 (larger windows) | in the article's supplementary material |
| Table 7 (multilayer) | `tools/run_multilayer.py 1799 3600 out.json 60 2015 sst_minus_p90="1,-1,0,0" sst_minus_p50="1,0,-1,0" two_climatologies="2,-1,-1,0" offshore_sst_minus_p90="1,-1,0,0;0;3" offshore_two_climatologies="2,-1,-1,0;0;3" -- sst_20150815.i16 p90_0815.i16 p50_0815.i16 offshore50.i16` and `... 60 2016 day_to_day="1,-1" -- sst_20150815.i16 sst_20150814.i16` |
| Table 8 (adversarial) | `tools/run_worstcase.py out.json 256 512 1024 2048` |
| Table 9 (proof systems) and Fig. 5 (published claim) | in the article's supplementary material |

The per-query results behind every table except Tables 5 and 9 are in `paper/query-time-connectivity/data/`, and
`paper/query-time-connectivity/gen_numbers.py` turns them into the matching numbers, tables and figures. The final number
script is in the article's supplementary material.

## NOAA OISST v2.1 (choosing a climatology, Q8)

Daily AVHRR-only files from the Registry of Open Data on AWS
(`https://noaa-cdr-sea-surface-temp-optimum-interpolation-pds.s3.amazonaws.com/data/v2.1/avhrr/YYYYMM/oisst-avhrr-v02r01.YYYYMMDD.nc`):
13-17 March of 1982-2023 and 15 March 2024 (211 files; names, sizes and SHA-256 in
`paper/query-time-connectivity/data/oisst_sources.csv`).

    python tools/data/oisst_baselines.py <dir with the .nc files> layers_oisst
    python tools/baseline_census.py layers_oisst census.json
    python tools/run_baseline_sweep.py layers_oisst sweep.json 60 2028 135 65 196 243
