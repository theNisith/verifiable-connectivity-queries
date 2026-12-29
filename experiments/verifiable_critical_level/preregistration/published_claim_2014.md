# Added test: a published claim about the 2014 warm anomaly off Oregon

Written on 28 December 2026, after the paper's other results, and committed before any 2014 temperature value was
used as a target or any connectivity was computed on it. This is an added, post hoc test. It is not part of the
pre-registered 2012 held-out run (`heldout_heatwave_2012.md`) and does not touch its data.

**Question.** The paper's other workloads use random pairs of cells. Can our certificates check a claim that others
published, about two places that they name, and what does that cost compared with a download?

## The claim

Peterson et al. (2017), J. Geophys. Res. Oceans 122(9), 7267-7290, doi 10.1002/2017JC012952, Sections 1.1, 3.4, and
4.3: in June to August 2014, upwelling winds kept the surface expression of the northeast Pacific warm anomaly ("the
Blob") offshore of Oregon. It moved into continental shelf waters by mid-September 2014. At NOAA buoy 46050 off
Newport, the temperature anomaly, negative on most dates from June to early September, rose overnight on 14
September from about -2 to +4 degC. Bond et al. (2015), Geophys. Res. Lett. 42, 3414-3420, doi 10.1002/2015GL063306,
define the anomaly by the box 40-50 N, 150-135 W.

The buoy shows that the shelf warmed. It does not show that this warm water was joined to the offshore body. That is
a connectivity statement about a derived field, and it is what we test on a public 1-km analysis.

## What we knew when we fixed this plan

The two papers above, other published accounts of the event, and our own results for other dates. We read the
store's coordinate arrays and metadata to find the cells below. No 2014 temperature map or value of the store was
looked at. One five-day chunk of August 2014 went into the percentiles of the 2015 development layer, as one of its
16 years.

## Fixed before the run

- **Data.** MUR SST v4.1, public Zarr store `s3://mur-sst/zarr-v1`, `analysed_sst`, lat chunk 7 and lon chunk 1 (the
  paper's development window: 1799 x 3600 cells, 35.94-53.92 N, 143.99-108.00 W, 0.01 degree). Daily fields for
  09:00 UTC. Target days: every day from 2014-06-01 to 2014-10-31 (153 days).
- **Layers.** Four per day, in units of 0.001 K, one commitment (root) per day, in this order:
  1. SST of the day, as stored.
  2. P90, the 90th percentile of the reference samples, linear interpolation.
  3. M, their mean.
  4. S, their standard deviation (n - 1).
  The reference samples of a cell are, as for the paper's other heatwave layers, the five days of the store's time
  chunk that contains the same calendar date, in each year 2003-2019 except 2014 (80 samples). P90 and M are rounded
  in integer arithmetic, ties to even, so they do not depend on the NumPy version. S is rounded to the nearest unit.
  Cells that are void on the day are void in all layers.
- **Fields.** Weights over (SST, P90, M, S). All use the same daily root.
  - A, anomaly: (1, 0, -1, 0), SST minus the mean.
  - H1 to H4, marine-heatwave categories of Hobday et al. (2018), Oceanography 31(2), 162-173, doi
    10.5670/oceanog.2018.205: category k starts at M + k (P90 - M), so H_k = SST - k P90 + (k - 1) M, with weights
    (1, -1, 0, 0), (1, -2, 1, 0), (1, -3, 2, 0), (1, -4, 3, 0).
  - T, in the style of NOAA's California Current heatwave tracker, which groups contiguous cells whose anomaly
    exceeds 1.29 standard deviations: 100 SST - 100 M - 129 S, weights (100, 0, -100, -129).
- **Joined.** Two cells are joined in a field on a day when the certified critical level B is at least 1 (one stored
  unit), that is, when a path of 4-neighbor cells with positive values joins them.
- **Main pair.** s = 45.00 N, 142.50 W, the center of the box of Bond et al. (row 892, column 149). u = 44.63 N,
  124.37 W, the MUR cell nearest to the study location of Peterson et al., 44.625 N, 124.375 W, ties toward north
  and east (row 929, column 1962). Rows run from north to south.
- **Other pairs, field H1 only.** All 27 pairs of nine offshore cells (47.50, 45.00, 42.50 N by 142.50, 140.00,
  137.50 W: rows 642, 892, 1142, columns 149, 399, 649) and three shelf cells: u above, buoy 46050 (44.679 N,
  124.535 W in the station page of the National Data Buoy Center, row 924, column 1946), and station NH-5 (44.6517
  N, 124.1770 W, row 927, column 1981). They show whether the outcome depends on the chosen cells. A cell that turns
  out to be land is reported as such and not replaced.
- **Engine.** Unchanged `native/vcl_native.cpp` (SHA-256
  a6c34b372267d5fa55f49e83a7348b7e807bfdf0884ae78d80a21264b25384e7), `g++ -O2 -std=c++17`, block format, b = 3,
  default prover. Timings come from runs with one process at a time.

## Decision rule

The arrival day is the first day of the first run of at least five consecutive days on which the main pair is joined
in H1 (five days is the minimum length of a marine heatwave in the definition of Hobday et al., 2016). A run that is
already under way on 1 June does not count, because its start is not in the test period. The claim is **supported**
by this data set if the arrival day is from 11 to 17 September 2014, that is, within three days of 14 September. The
margin allows for a gap-free daily analysis that carries information between days, for its nominal hour, and for the
words "mid-September" in the paper. Any other outcome, including no such run, counts as **not supported**.

Reported without a rule: joined days before 14 September and from that day on, for every field and pair; the witness
of each certificate (whether an endpoint itself is below the level, or both are above it and a ring of colder water
separates them); the arrival day of each of the 27 pairs; the highest category in which the main pair is joined on
each day.

## Measures and checks

- Certificate bytes, proving and verification time for the 918 certificates of the main pair (153 days x 6 fields).
- Download size of the layers they need: SST and P90 of all days for H1 alone, and all four layers for the six
  fields. Compression as in the paper (Blosc LZ4, level 5, byte shuffle) and the stronger codec of the larger-window
  test (Blosc Zstd, level 9, bit shuffle). Also the bounding box of s and u (zlib 6).
- Every certificate must be accepted by a separate verifier process that reads only the day's manifest and the
  certificate.
- Every level must equal two independent computations: SciPy's labeling of 4-connected components at B and at B + 1,
  and the level of the precomputed merge-tree ordering (`native/krt_baseline.cpp`) built for that field and day. The
  ordering program reads 16-bit fields, so field T, whose values are larger, has only the first check.
- The daily root must be the same for all six fields.

## Limits, known in advance

A certificate proves a statement about the committed analysis, not about the ocean, and it does not explain why the
water warmed. We play the owner here, because the producer of MUR does not publish such commitments. The climatology
is the simplified one of the paper (16 years, five days per year, no smoothing), and the test is one event at one
place.

## Reporting

The paper reports the outcome of the rule and the costs whichever way they go. No cell, day, field, or setting is
changed after looking at results. If something must be rerun, the reason is recorded below.

## Deviations

Nothing in the plan was changed: no cell, day, field, rule, or setting. Four notes on how the run went, all of 28 December
2026.

1. The machine stopped during the step `pairs`, after 86 of 153 days. That step writes its results only at the end, so none
   of them had been saved or read. The steps `pairs`, `separate`, `check`, `sizes`, and `summary` were started again with the
   same code, data, and settings. The 918 certificates of the main pair (step `bench`, with the reported times) had been
   saved before and were not repeated.
2. The result of the main pair was read, and the rule applied to it, before the other pairs and the checks were finished.
   The rule uses only the main pair.
3. The timed step ran one process at a time, as planned, but drafts of the paper were typeset on other cores of the same
   machine meanwhile. The reported times are therefore not those of an idle machine.
4. On 1 June, 202 cells of field H4 are below the 16-bit range that the ordering program reads (the lowest is -32.900 degC), so
   the step `check` left out the ordering for that field and day, as it does for T. We repeated this one ordering with these
   cells raised to the lowest value that fits. This cannot change a level of -5.409 degC, and the ordering gave the same level.

Names: the paper writes E_1 to E_4 for H1 to H4, because H1 to H5 are the rules of its held-out run.
