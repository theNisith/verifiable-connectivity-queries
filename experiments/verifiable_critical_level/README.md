# Verifiable critical-level connectivity: Python reference prototype

Python 3.11 + NumPy reference implementation, written before the C++ engine. The results in the paper come from the
C++17 prover and verifier in `native/` (see `native/README.md`).

| File | Role |
|---|---|
| `vcl/archive.py` | Tiled archive + Merkle commitment (leaf = index, min, max, valid count, H(mask), H(payload)) |
| `vcl/server.py` | Untrusted server: widest-path critical level, first/tile-aware paths, component/min-cut barriers |
| `vcl/certificate.py` | Certificate assembly and the independent client `Checker` (dual-edge parity barrier check) |
| `vcl/oracle.py` | Exhaustive thresholded-BFS reference |
| `tests/test_vcl.py` | 2,880 oracle-checked certificates over 4 modes + 7 mutation tests |
| `bench_sizes.py` | Indicative size benchmark on synthetic fields (not paper evidence) |

Run from this folder with Python 3 and NumPy:

```
python -m unittest discover -s tests -v
python bench_sizes.py 128 16 20
```

Status: development prototype. Pure-Python max-flow and Dijkstra are for correctness only; all scale experiments use the C++ engine.
