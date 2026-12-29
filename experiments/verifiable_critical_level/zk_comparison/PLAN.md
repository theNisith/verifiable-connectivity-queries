# Test plan: the full query statement in general-purpose proof systems

Written on 24 December 2026, after version 71 of the paper, and committed before any measured run. This is an
added, post hoc test. It uses only the 2015 development data and does not touch the held-out data.

**Question.** What do existing succinct proof systems need to prove the paper's whole query statement (authenticated
layers, a field chosen at query time, and the exact critical level of two cells), and how does that compare with the
paper's certificates on the same inputs? Version 71 measured only input hashing in gnark and extrapolated it.

## What was seen before this plan

Both circuits were developed and tried on pilot queries (seed 99) on windows of 16, 64, 256 and 1,024 cells a side at
other positions, and the Plonky3 prover on two development queries of the full grid. In those pilots Plonky3 needed
about 0.12 s at 256 x 256, 1.7 s at 1,024 x 1,024 and 13 s on the full grid, far below the hashing-only extrapolation
in version 71 (44 minutes and 17 hours). The pilots chose the designs and settings below. No pilot number is reported
as a result.

## Statement and designs

Public: weights, offset, B (or "connected at no level"), s, u, and the owner's commitment. The prover does not prove a
search. It proves a set of path cells (connected at B) and a set of cells around s with a boundary at most B
(not connected at B + 1). This costs a constant number of constraints per cell.

| Name | System | Raster commitment | Settings |
|---|---|---|---|
| G-key | gnark 0.16.5, Groth16, BN254 | compiled into the owner's keys, so nothing is hashed per query | one key per raster |
| G-hash | same | Poseidon2 digest (width 8), proved per query | one key per grid size |
| S-fast | Plonky3 0.8.0, batch STARK, KoalaBear, degree-4 extension, Poseidon2 Merkle trees | preprocessed columns, committed once by the owner | rate 1/2, 90 queries, 16-bit grinding |
| S-small | same | same | rate 1/8, 30 queries, 16-bit grinding |
| Ours | `native/vcl_native.cpp`, unchanged, `g++ -O2`, block format, b = 3 | SHA-256 min/max quadtree | default prover |

Choices that favor the proof systems: the trusted owner of the paper's model may run Groth16's key generation, so no
ceremony is counted; the raster is committed once in three of the four designs; hashes are the ones made for each
system; the proofs are not required to hide anything; the FRI settings give about 95 to 104 bits only under the usual
conjectured analysis (about 60 bits proven, by Plonky3's own calculator), against 128-bit collision resistance for our
SHA-256; both provers use all four cores and the CPU's vector instructions, ours uses one core and plain -O2.
Limits: the circuits fix two layers, take no mask, treat a cell as undefined if either layer is void, and the Plonky3
design supports |offset| + 32768 (|w1| + |w2|) < 2^28 (ours: 2^31 - 2).

## Inputs

MUR SST of 15 August 2015 and its 90th percentile (the paper's development layers, SHA-256 checked), field `1,-1`.
Nested square windows of side 16, 32, 64, 128, 256, 512 and 1,024 centered on cell (1212, 612), and the full
1,799 x 3,600 grid. Windows: 30 pairs each, seed 20152 + side, uniform over cells valid in both layers, Manhattan
distance at least a third of the side. Full grid: the paper's 30 development pairs (`heatwave_dev_pairs.txt`).

| Design | Sides |
|---|---|
| Ours, S-fast | all, and the full grid |
| S-small | up to 1,024 (the field's root of unity is too small for the full grid at this rate) |
| G-key | up to 512 (memory of the 15 GB machine) |
| G-hash | up to 256 (same reason) |

## Measures

Per query: proving time from the query to serialized bytes (search included for every system), verification time from
bytes (mean of 20 after a warm-up, 5 on the full grid), proof bytes, level. Our bench is run five times; each query's
time is its median. Per run: owner's one-time work (key generation or commitment), key sizes, peak memory of the whole
process, and for the proof systems the peak after the owner's step. Medians over the 30 queries, and medians of
per-query ratios with 95% percentile-bootstrap intervals (10,000 resamples, seed 1). One process at a time, same
4-core, 15 GB cloud machine type as the paper.

Correctness: every proof must verify, all systems must give the same level, and claims of B - 1 and B + 1 must be
rejected. The unit tests must pass (`go test`, `cargo test --release`): random grids against an oracle, every witness
choice on tiny grids, altered proofs, queries and rasters.

## Reporting

Every design, size and measure is reported, including those where the paper's method is worse. We expect it to be
worse in proof size against Groth16 everywhere and possibly in several measures on small grids. The main numbers are those of the
full grid (S-fast against ours) and the smallest side from which our certificate prover is faster than each design.
Groth16 on the full grid is extrapolated linearly from its two largest runs and labeled as such. No window, seed,
query or setting is changed after looking at the results; reruns and deviations are recorded below.

## Deviations

- Memory (24 December 2026). The peak memory of the whole process, as `run.py` first recorded it, was never below the
  memory of `run.py` itself, which holds the layers (Linux passes the peak of the starting process on). This made
  our own peak look larger than it is. The first values are kept in the raw files (`process_peak_mb`) but not used.
  For the proof systems the summary uses the peaks that the programs read inside their own process. For ours, one
  extra run per size (`memory:<side>`) starts the program from a bare interpreter. Times, sizes and levels come from
  the planned runs only.
- Our proving time (24 December 2026, noticed after the runs). The plan says every proving time ends with serialized
  bytes. The unchanged `vcl_native` bench stops its clock before serializing the certificate, as the paper states.
  The difference is the time to write a few kilobytes.
- Conjectured security on the full grid is 92.5 bits by the calculator, slightly below the range given above.
