# Verifiable Connectivity Queries over Query-Time Fields: code and data

Code and data behind the article "Verifiable Connectivity Queries Over Query-Time Fields on Untrusted Cloud-Hosted
Rasters".

- `experiments/verifiable_critical_level/native/`: the dependency-free C++17 prover and verifier (`vcl_native.cpp`) and the
  owner-precomputed ordering baseline with serialized proofs (`krt_baseline.cpp`); build commands in its README.
- `experiments/verifiable_critical_level/tests/`: exhaustive and tamper tests (`python -m unittest discover -s tests`).
- `experiments/verifiable_critical_level/tools/`: experiment runners, data preparation (`tools/data/`, with sources),
  the independent ordering-proof checker (`verify_krt_proofs.py`).
- `experiments/verifiable_critical_level/zk_microbench/`: the succinct-proof micro-benchmark (gnark).
- `experiments/verifiable_critical_level/preregistration/` and `preregistration_history.txt`: the held-out
  pre-registration and the commit history showing it predates the held-out results.
- `paper/query-time-connectivity/data/`: per-query results behind every table and figure except the larger-window
  test, the comparison with general-purpose proof systems, and the test of a published claim; `gen_numbers.py`
  regenerates the matching numbers. These three tests, the latest edge-case tests, and the final number script are in the
  article's supplementary material.

All inputs are public: MUR SST v4.1 (doi:10.5067/GHGMR-4FJ04), NOAA OISST v2.1 (doi:10.25921/RE9P-PT57) and two elevation
tiles of the Terrain Tiles dataset (Registry of Open Data on AWS), which merges SRTM with other sources.

## License

Source code is released under the Apache License 2.0 (`LICENSE`, `NOTICE`). The per-query results, figures and
pre-registration documents are released under CC BY 4.0 (`LICENSE-DATA.md`). The input datasets are not
redistributed here and remain under their providers' terms. Please cite the article (see `CITATION.cff`).

Archived release: https://doi.org/10.5281/zenodo.25245663 (all versions: https://doi.org/10.5281/zenodo.25245662).
