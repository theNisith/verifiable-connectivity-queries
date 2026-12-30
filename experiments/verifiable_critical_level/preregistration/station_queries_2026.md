# Added test: queries between real monitoring stations

Written on 29 December 2026, after all other results, and committed before any certificate, level or field value was
computed for a station pair. Only the station positions and their distances to land had been looked at (to see how many
stations fall in each group). This is an added test on the 2015 development day. It does not touch the pre-registered
2012 run or the 2014 test.

**Question.** The paper's cost results use random pairs of cells. Do they hold for questions that a user could ask: is
the warm water at an offshore buoy joined to the water at a coastal station? How many of these questions have a warm
answer at all?

## Fixed before the run

- Stations: `activestations.xml` of NOAA's National Data Buoy Center, created 2026-12-29T01:25:04 UTC (SHA-256
  0efe92bd2dee350893661919e3669db6ec8ebfd8f483723fc9103e0607a76c4e, taken from a public mirror repository and kept in
  `data/station_queries/`), types `buoy` and `tao` (moored buoys). Only positions are used. A station need not have
  existed in 2015.
- Cell: the MUR cell nearest to the listed position. If a layer is void there, the nearest valid cell within 3 rows and
  3 columns, otherwise the station is dropped. If two stations fall in one cell, the first identifier is kept.
- Groups by distance to the nearest land cell of the MUR grid (void cells of the large map D): *coastal* up to 50 km,
  *offshore* at least 100 km. Stations between them are not used.
- Field: SST - P90 on 2015-08-15 (`1,-1`), the layers of the paper. Warm means a value of at least 1 stored unit.
- Set S (map A, 6.5 million cells): every offshore-coastal pair. Default prover, `b = 3`, block format. The same pairs
  with tile certificates, with the start candidates of Corollary 1 (`VCL_RING_ROOTS=path`), and with the precomputed
  ordering (q = 4).
- Set L (map D, 207 million cells): 200 offshore-coastal pairs drawn without replacement from all such pairs of map D
  (NumPy `default_rng(2029)`, stations sorted by identifier), with the start candidates of Corollary 1, which the paper
  recommends for large maps. No ordering is built for this map.
- Checks: every certificate must verify, and every level must equal SciPy component labeling at B and B + 1.
- Measures: certificate bytes (median, 95th percentile, largest); share of ring certificates; proving and verification
  times; per-query ratio to the ordering's proof and to the tile certificate; compressed download (LZ4 as in the paper)
  over certificate; time of proving, transfer at 50 Mbit/s and verification against the time of the download; total
  bytes of all questions of set S and of one offshore buoy with all coastal stations, against the download.
- Threshold answers: share of pairs whose level is at least 1 (joined through warm water); among the others, how many
  have an endpoint that is not warm and how many have two warm endpoints separated by cooler water. Certificate sizes
  for each of the three groups. The same shares are counted for the paper's 200 random development pairs and the 50
  random pairs of map D from their stored results.
- 95% intervals: percentile bootstrap that resamples offshore stations and coastal stations independently (10,000
  resamples, seed 1) for set S, because pairs share stations, and resamples pairs for set L.

## Reporting

All pairs are reported, whichever way the results go, including failures and any case where the download or the
ordering is better. No station, pair, seed or setting is changed after looking at results.

## Deviations

- The first run of set S was stopped after 192 of 550 queries to save time: its order of steps would have repeated the
  whole set only to write the block lists that the succinct-certificate test needs. Its partial output had been looked
  at (count, sizes, times). The set was started again from its first query with the same pairs, engine and settings.
- To save time, set S and set L run at the same time, each on its own core of the 4-core machine, and the untimed runs
  (tile certificates, ordering) run beside other work. This can only make the reported times longer.
- Set L was split into two processes (pairs 1 to 100 and 101 to 200 of the fixed list) to save time, after 7 queries had run. Together
  they needed more memory than the machine has, and the system stopped the first process after its query 13. Its remaining pairs run after
  the second process has ended. Program and settings are the same throughout, and the outputs are joined in the order of the list.
- The independent check first had no case for pairs that are joined at no level (22 pairs of set S, whose coastal cell lies in a water
  body that the grid separates from the ocean). It now checks for them that no path of defined cells exists. Changed before the check ran.

## Added on 30 December 2026, after the results

- The article compares the certificates of all 550 questions, sent one by one, with the download. `tools/measure_station_batch.py`
  also measures them joined in the order of the list and compressed together. This measurement was not planned. It proves the same
  pairs again, and every level and size equals the stored run.
