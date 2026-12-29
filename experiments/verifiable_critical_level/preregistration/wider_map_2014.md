# Added test: the Oregon question on a wider map

Written on 29 December 2026, after the results of `published_claim_2014.md` and `design_tests_2026.md`, and committed before
any temperature outside the original map was used for these days. It is a post hoc sensitivity test. The rule and the outcome of
the original plan stay as they were, and its cells, days, field, and rule are used unchanged. Only the map around them grows.

**Why.** A path of warm water can also run outside our map (35.94-53.92 N, 143.99-108.00 W). A ring of cooler blocks that closes
inside the map rules that out. A ring that closes over the map's edge does not. We looked at the rings of the main pair on 15,
16, and 17 September 2014: those of 15 and 16 September lie inside the map, and that of 17 September leaves it over the southern
edge. The outcome (arrival on 18 September, one day outside the margin) could therefore depend on the map.

**Which days matter.** A wider map can only join more pairs, never fewer. By the stored values of E_1, no pair has both cells warm
on five consecutive days before 18 September unless the run contains 17 September, and no such run starts before 15 September.
Only 15, 16, and 17 September can therefore change the arrival day of any of the 28 queries (the main pair and the 27 pairs).

## Fixed before the run

- **Data.** MUR, the same store, layers SST and P90, built by the unchanged `tools/data/mur_season.py` one source chunk at a time.
- **Maps.** Window B of `larger_window_2015.md`: latitude chunks 6-7 and longitude chunks 0-1 (3,598 x 7,200 cells, 17.95-53.92 N,
  179.99-108.00 W). If the main pair is cut there on a day and its ring again leaves the map, window C as well (latitude chunks
  4-7, longitude chunks 8, 9, 0, 1, 7,196 x 14,400 cells).
- **Queries.** The 28 queries at the same places, field E_1 = SST - P90, on 15, 16, and 17 September 2014.
- **Engine.** Unchanged `native/vcl_native.cpp`, block format, b = 3, ring roots from the widest path. Every certificate must verify, and
  every level must equal SciPy's labeling at B and B + 1.
- **OISST.** The same three days and the same window (its quarter-degree cells inside the MUR window), built as in part B of
  `design_tests_2026.md`.
- **Reading.** A pair is joined on a day if B >= 1. The arrival day is computed by the original rule from these three days and the
  stored days. It is reported whichever way it goes, next to the original outcome and labelled post hoc. Also reported: whether each
  ring of the main pair leaves the map.

## Deviations

None. Window C was not needed: on window B, the rings of the main pair lie inside the map on all three days, in both products.

## Results and one addition (29 December 2026)

All 84 MUR levels (28 queries, three days) are the same as on the original map, and the arrival day stays 18 September for all pairs. In
OISST, no level reaches the threshold on these days, and those of the main pair are unchanged.

After reading the levels, we added a check that settles larger maps in general. For every query and day, the connected region of cells
above the level that holds the shelf cell does not touch the edge of the original map, in both products. Cells at or below the level or
land enclose it, so no path outside the original map can raise the level. An independent computation on a map six times as large as the original (MUR, 17
September) gave the same levels.

The remark on days above uses MUR values. In OISST, nine pairs are warm at both places from 14 September on. A run of five days from
there would also contain 17 September, on which no pair is joined, so their arrival day does not change either.
