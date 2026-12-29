# Added tests on design choices and on the robustness of the Oregon test

Written on 28 December 2026, after all other results of the paper, and committed before any of the runs below. The
tests answer comments of readers on the finished manuscript. They are post hoc: the daily levels of the Oregon test and
the certificate sizes on the 200 development queries were already known. We expect from those levels that a lower
threshold gives an earlier arrival. Nothing here replaces the rule or the outcome of `published_claim_2014.md`, which
stay as they were. Every result is reported, whichever way it goes.

## A. Threshold shift in the Oregon test

From the stored certified levels of field E_1 (H1), without new certificates: for shifts d = -0.4, -0.3, ..., +0.4
degC, two cells count as joined if B >= 1 + 1000 d. The same rule (first run of at least five joined days that starts
after 1 June, within 153 days) gives an arrival day for the main pair and for each of the 27 pairs. The range is a little
wider than the 0.36 degC average difference between MUR and a multi-product ensemble in Chin et al. (2017).

## B. The same question on a second product

NOAA OISST v2.1 daily, quarter-degree grid (Registry of Open Data on AWS). Crop: the 0.25-degree cells inside the MUR window
(centers 36.125 to 53.875 N, 143.875 to 108.125 W). Same days, same 16 reference years, and the same five calendar days per
date as the MUR climatology (the chunk of the store that contains the date), linear 90th percentile rounded to the stored
0.01 degC. Main pair: the cells nearest to the same two places, ties toward north and east. Field E_1, joined if B >= 0.01 degC
(one stored unit), same arrival rule, and the shifts of part A. The 27 pairs likewise. A target cell that is land is moved to
the nearest valid cell and reported. Levels by our engine, checked by labeling at B and B + 1.

## C. What a wrong server would answer

The attack is a server that saves work silently. On the 153 days, for the main pair and E_1, the arrival day and the number of days with a
different joined/not joined answer, if the server computes the exact level on
  1. block means of SST and P90 over 2, 4, 8, 16, and 32 cells (mean of valid cells, void if none is valid),
  2. every 2nd, 4th, 8th, 16th, and 32nd cell (the middle cell of each block),
  3. the full grid with 8 instead of 4 neighbors,
  4. the full grid with the mean in place of P90 (known already from the main test).
In 1 and 2, the query cells are the blocks that contain s and u. If such a block is void, the nearest valid block is used.

## D. One joint tree or one tree per layer

`native/per_layer_trees.cpp`: a real prover and verifier with one Merkle quadtree per layer, which reveals only the used
layers. Search and geometry are those of the main engine, and node positions are stored once. Checked before on random
grids only. Runs, all with b = 3:
  1. the 200 development queries, SST - P90, two committed layers;
  2. the 60 queries of every field of the multilayer table (commitments C4 and C2);
  3. the 60 queries of SST - P90 of that table under a commitment of only SST and P90. This is the matched comparison of two
     and four committed layers.
Reported: bytes, verification time, hash storage, and 50 random bit flips per certificate, of which none may give a wrong level.

## E. Storage against proof size for the ordering

On the 200 development queries: the ordering with buckets of 2^q entries, q = 4, 5, ..., 10 (the paper uses the setting with the
smallest proofs), and our certificates with b = 3, 4, 5, 6. Reported: owner storage relative to the raster of two layers and to
one 16-bit field, median and 95th-percentile proof size, the size ratio, and the number of queries after which building an
ordering for a new field would save bytes.

## F. Proving only the certificate check

No new proof system run. We count the SHA-256 compressions that the verifier of a certificate computes and multiply
them by the cost per compression measured earlier with gnark (`data/zk_microbench.json`). This is an estimate of the hash part
only, so it is a lower bound for that circuit library and hash, not for every proof system.

## Deviations

Nothing in the plan was changed: no data, query, shift, or setting. Notes on the runs, all of 28 December 2026.

1. No target cell of part B is land, so none was moved. In part C, no coarse block that holds a query cell is void.
2. A time limit stopped the last run of part E (b = 6) after 195 of 200 queries, and we repeated it in full. Sizes do not depend on
   the run. The first runs of part E overlapped the last run of part D (the day-to-day field), so the times of these runs are not
   those of an idle machine. The paper reports verification times only for the 200 development queries of part D.
3. The arrival days of the 27 pairs under every shift are in `data/design_tests/threshold_shift.json` and `oisst.json`. For MUR and a
   threshold higher by 0.1 degC, 15 of the 27 pairs still have a run, which starts between 27 September and 7 October.
4. The per-query sizes of part D under the joint tree equal the published ones of the multilayer table and of the 200 queries.
