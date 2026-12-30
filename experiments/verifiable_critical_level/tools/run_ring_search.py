"""Compare the planar ring search (Corollary 2) with the two earlier searches: Section S10 of the supplementary results.

  python tools/run_ring_search.py random  <out_dir>                                  four seeds at once, 60,000 ring queries each
  python tools/run_ring_search.py hard    <out_dir>                                  grids built to be slow, one run at a time
  python tools/run_ring_search.py real    <out_dir> <name> <pairs.txt> <parts> <rows> <cols> <field> <layer.i16>...

Added after version 81 of the article, without a plan. native/ring_search.cpp does the work and stops on any disagreement.
"hard" reads the peak memory through the resource module and needs Linux. Timings of "real" are only meaningful with parts = 1.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PEAK = ("import resource, subprocess, sys, json; r = subprocess.run(sys.argv[1:], capture_output=True, text=True, check=True); "
        "print(json.dumps({**json.loads(r.stdout), 'peak_mb': round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 1)}))")
# the default search and the search of Corollary 1 are left out where one run takes more than a few minutes
HARD = [(f, n, m) for f in ("checker", "winding") for n in (256, 512, 1024) for m in ("handover", "default", "path")
        if not (m == "path" and (f, n) in (("checker", 1024), ("winding", 512), ("winding", 1024)))]


def parallel(cmds):
    procs = [subprocess.Popen(c, stdout=subprocess.PIPE, text=True) for c in cmds]
    outs = [p.communicate()[0] for p in procs]
    assert all(p.returncode == 0 for p in procs), "a run failed: " + "".join(o[-300:] for o in outs)
    return [json.loads(line) for o in outs for line in o.splitlines()]


def main():
    cmd, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        exe = str(Path(tmp) / "ring_search")
        subprocess.run(["g++", "-O2", "-std=c++17", "-o", exe, str(HERE / "native" / "ring_search.cpp")], check=True)
        if cmd == "random":
            name, res = "random", parallel([[exe, "random", str(seed), "60000"] for seed in (1, 2, 3, 4)])
        elif cmd == "hard":
            name, res = "hard", []
            for f, n, m in HARD:
                r = subprocess.run([sys.executable, "-c", PEAK, exe, "hard", f, str(n), m], capture_output=True, text=True, check=True)
                res.append(json.loads(r.stdout))
                print(r.stdout.strip(), flush=True)
        else:
            name, pairs, parts, rows, cols, field, *layers = sys.argv[3:]
            res = sorted(parallel([[exe, "real", rows, cols, field, pairs, parts, str(k), *layers] for k in range(int(parts))]), key=lambda d: d["pair"])
    (out / f"{name}.jsonl").write_text("".join(json.dumps(d) + "\n" for d in res))
    print(name, len(res), "lines")


if __name__ == "__main__":
    main()
