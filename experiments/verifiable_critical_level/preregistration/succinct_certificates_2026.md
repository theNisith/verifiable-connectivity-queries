# Added test: a Groth16 proof that a certificate is valid

Written on 29 December 2026, after three pilot proofs and before the timed runs. This replaces the estimate in the
paper's section on design alternatives ("Proving only the certificate check").

**Question.** Proving the paper's whole statement in Groth16 is slow, because every cell of the grid enters the proof.
How long does it take to prove only that a block certificate is valid, and how small is the answer?

**What is proved** (`zk_wrap/circuit.go`). Public: root, weights, offset, B, s, u. The prover knows a corridor of blocks
high at B from s to u, and an endpoint block or a closed ring of blocks low at B with an odd number of crossings, all
with bounds from the committed quadtree. The commitment is the same min/max quadtree with Poseidon2 (BN254) in place of
SHA-256 and digests from side 4 up. The ring's curve runs from one contact of neighboring blocks to the next along a
column and a row inside each closed block, so Theorem 2 applies to it unchanged. Not covered: queries with B = bottom,
masks, and certificates that use the root block. Neither the circuit nor the program has been audited.

**What the pilots fixed.** Three circuit sizes (opened nodes, corridor slots, ring slots): S = 96, 80, 2;
M = 224, 128, 136; L = 448, 256, 160. They were chosen from the block counts of the 200 development certificates, so on
those pairs the fit is not a finding. Each query uses the smallest circuit that holds it.

## Fixed before the timed runs

- Set 1: the 200 development pairs (SST - P90, 2015-08-15, map A), certificates of the default prover.
- Set 2: all pairs of set S in `station_queries_2026.md`, with the same three circuits. Pairs that fit no circuit are
  counted and reported.
- Runs with one thread (as in the paper's other runs) and with four (as in the paper's proof-system comparison), nothing
  else running on the machine.
- Measures: time from the certificate to the proof (opening the tree, solving, Groth16), to which the certificate's own
  search time is added; proof bytes; verification time (mean of 20 repetitions per proof); constraints, key sizes, setup
  time, peak memory; the owner's time to build the Poseidon2 tree.
- Checks: every proof must verify, and must be refused for B + 1, B - 1, another weight, and another root.
- Comparison per query with our certificate, the precomputed ordering's proof (q = 4), and the stored full-statement
  results. Medians, 95th percentiles, and 95% bootstrap intervals (10,000 resamples of pairs, seed 1).

## Reporting

Whatever the outcome, with the costs: a trusted setup per circuit size, a second commitment by the owner, and proving
times longer than those of the plain certificate.

## Deviations

- Written before the timed runs: only the four-thread runs have the machine to themselves. The one-thread runs of sets 1
  and 2 run at the same time, each on its own core, which can only make their times longer.
- The one-thread runs also share the machine with the runs of `station_queries_2026.md`, at most one process per core.
- The first one-thread runs stopped at the first pair whose cells are joined at no level (B = bottom), which the circuit does not cover
  by design. The program now counts such pairs as not covered, and the runs were started again from their first pair. There are 3 such
  pairs in set 1 and 22 in set 2.
- Written before the repeated runs: the first version of the circuit was unsound. Two children's packed bounds share one hash input,
  and their parts were not range-checked, so a cheating prover could change the bounds of one child and let its unopened sibling absorb
  the difference. A review of the draft built such a proof of a false level. The tests listed above had not found it, because they only
  changed single values. The circuit now checks that every packed pair of bounds has 64 bits. `zk_wrap/forge_test.go` replays the attack
  on all four children, for corridor, endpoint and ring blocks. All proofs and times of the first version were discarded, and sets 1
  and 2 are run again with new keys, the same circuit sizes, pairs and certificates. The one-thread runs again share the machine, one
  process per core, and the four-thread runs have it to themselves.
