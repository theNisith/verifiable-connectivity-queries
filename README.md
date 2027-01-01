# Verifiable Connectivity Queries over Query-Time Fields: code and data

Code and data behind the article "Verifiable Connectivity Queries Over Query-Time Fields on Untrusted Cloud-Hosted
Rasters".

- `experiments/verifiable_critical_level/native/`: the dependency-free C++17 prover and verifier (`vcl_native.cpp`) and the
  owner-precomputed ordering baseline with serialized proofs (`krt_baseline.cpp`), and the variant with one tree per
  layer (`per_layer_trees.cpp`); build commands in its README. `ring_planar.h` is an optional ring search with a better
  worst case, off by default, and `ring_search.cpp` compares it with the two other ring searches.
- `experiments/verifiable_critical_level/tests/`: exhaustive and tamper tests (`python -m unittest discover -s tests`).
- `experiments/verifiable_critical_level/tools/`: experiment runners, data preparation (`tools/data/`, with sources),
  the independent ordering-proof checker (`verify_krt_proofs.py`).
- `experiments/verifiable_critical_level/zk_comparison/`: the full statement in two general-purpose proof systems (gnark
  and Plonky3).
- `experiments/verifiable_critical_level/zk_wrap/`: a Groth16 proof, 196 bytes long, that a certificate is valid (gnark).
- `experiments/verifiable_critical_level/zk_microbench/`: an earlier hashing micro-benchmark (gnark), no longer cited.
- `experiments/verifiable_critical_level/preregistration/` and `preregistration_history.txt`: the held-out
  pre-registration, an excerpt of the authors' private commit log that lists it before the held-out results (no third party has
  confirmed the times), and the plans of the later tests.
- `paper/query-time-connectivity/data/`: per-query results behind every table and figure; `gen_numbers.py` regenerates the
  numbers and tables of the article.

`Supplementary_Results.pdf` describes the tests that the article only summarizes.

These parts were added after release 1.0.0 and are not in the archived release below: the edge-case tests, the larger maps, the
questions between real buoys, the test of a published claim (one manifest and 153 certificates, checked in seconds and without any
raster by `python tools/verify_published_claim.py`), the comparison with general-purpose proof systems, the Groth16 proof of a
certificate, the design tests with the sensitivity checks, and the forgery tests with a second verifier. The plans are in
`preregistration/` or next to the code. The correctness tests and a few later measurements have no plan.
The planar ring search and its tests (Section S10 of `Supplementary_Results.pdf`) were added last, without a plan.

All inputs are public: MUR SST v4.1 (doi:10.5067/GHGMR-4FJ04), NOAA OISST v2.1 (doi:10.25921/RE9P-PT57) and two elevation
tiles of the Terrain Tiles dataset (Registry of Open Data on AWS), which merges SRTM with other sources.

## License

Source code is released under the Apache License 2.0 (`LICENSE`, `NOTICE`). The per-query results, figures and
pre-registration documents are released under CC BY 4.0 (`LICENSE-DATA.md`). The input datasets are not
redistributed here and remain under their providers' terms. Please cite the article (see `CITATION.cff`).

Archived release: https://doi.org/10.5281/zenodo.25245663 (all versions: https://doi.org/10.5281/zenodo.25245662).
