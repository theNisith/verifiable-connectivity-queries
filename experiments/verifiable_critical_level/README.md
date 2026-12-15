# Verifiable critical-level connectivity (re-scoped Q1 paper): reference prototype

Python 3.11 + NumPy reference implementation of the Phase 1 theory note
(`docs/research/q1_rescope/Phase1_Theory_Note.md`).

| File | Role |
|---|---|
| `vcl/archive.py` | Tiled archive + Merkle commitment (leaf = index, min, max, valid count, H(mask), H(payload)) |
| `vcl/server.py` | Untrusted server: widest-path critical level, first/tile-aware paths, component/min-cut barriers |
| `vcl/certificate.py` | Certificate assembly and the independent client `Checker` (dual-edge parity barrier check) |
| `vcl/oracle.py` | Exhaustive thresholded-BFS reference |
| `tests/test_vcl.py` | 2,880 oracle-checked certificates over 4 modes + 7 mutation tests |
| `bench_sizes.py` | Indicative size benchmark on synthetic fields (not paper evidence) |

Run from the repository root (Python 3 with NumPy and SciPy):

```powershell
Set-Location experiments/verifiable_critical_level
python -m unittest discover -s tests -v
python bench_sizes.py 128 16 20
```

Status: development prototype. Pure-Python max-flow and Dijkstra are for correctness only; scale experiments need the C++ port (Phase 2b).
