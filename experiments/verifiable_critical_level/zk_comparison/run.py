"""Run the comparison in PLAN.md. One process at a time.

  python run.py <out_dir> <sst_20150815.i16> <p90_0815.i16> <dev_pairs.txt> <zkgrid> <starkgrid> <vcl_native> [job ...]

Jobs are <design>:<side>, for example ours:256, key:64, hash:64, fast:full, small:1024. Without jobs, all are run.
The job memory:<side> repeats ours once to measure its peak memory (see Deviations in PLAN.md).
Each job writes <out_dir>/<design>_<side>.jsonl; finished jobs are skipped.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

R, C, CENTER = 1799, 3600, (1212, 612)
SIDES = {"ours": [16, 32, 64, 128, 256, 512, 1024, "full"], "fast": [16, 32, 64, 128, 256, 512, 1024, "full"],
         "small": [16, 32, 64, 128, 256, 512, 1024], "key": [16, 32, 64, 128, 256, 512], "hash": [16, 32, 64, 128, 256]}
SIDES["memory"] = SIDES["ours"]


def window(side):
    return (0, 0, R, C) if side == "full" else (CENTER[0] - side // 2, CENTER[1] - side // 2, side, side)


def draw_pairs(valid, side):
    rng = np.random.default_rng(20152 + side)
    pairs = []
    while len(pairs) < 30:
        s, u = rng.integers(side, size=2), rng.integers(side, size=2)
        if valid[tuple(s)] and valid[tuple(u)] and abs(s - u).sum() >= side // 3:
            pairs.append(f"{s[0]} {s[1]} {u[0]} {u[1]}\n")
    return "".join(pairs)


# A child's reported peak is never below that of the process that started it, so commands are started from this bare
# interpreter (about 10 MB) and not from the script, which holds the layers.
START = "import os,resource,subprocess,sys; c=subprocess.call(sys.argv[1:]); " \
        "print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, file=sys.stderr); sys.exit(c)"


def run(cmd, env):
    """Standard output lines and the peak memory of the process in MB."""
    p = subprocess.run([sys.executable, "-I", "-S", "-c", START, *map(str, cmd)], env={**os.environ, **env},
                       capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"{cmd} failed with {p.returncode}: {p.stderr[-2000:]}")
    return [json.loads(x) for x in p.stdout.splitlines()], int(p.stderr.split()[-1]) * 1024 / 1e6


def main():
    out, sst, p90, dev, zkgrid, starkgrid, native = (Path(a).resolve() for a in sys.argv[1:8])
    jobs = sys.argv[8:] or [f"{d}:{s}" for d in SIDES for s in SIDES[d]]
    out.mkdir(parents=True, exist_ok=True)
    layers = [np.fromfile(p, "<i2").reshape(R, C) for p in (sst, p90)]
    for job in jobs:
        design, side = job.split(":")
        side = side if side == "full" else int(side)
        assert side in SIDES[design], job
        dest = out / f"{design}_{side}.jsonl"
        if dest.exists():
            continue
        r0, c0, rows, cols = window(side)
        cut = [a[r0:r0 + rows, c0:c0 + cols] for a in layers]
        valid = (cut[0] != -32768) & (cut[1] != -32768)
        pairs = out / f"pairs_{side}.txt"
        text = dev.read_text() if side == "full" else draw_pairs(valid, side)
        if pairs.exists():
            assert pairs.read_text() == text
        pairs.write_text(text)
        records = []
        if design in ("ours", "memory"):
            files = [out / f"tmp_{k}.i16" for k in range(2)]
            for f, a in zip(files, cut):
                np.ascontiguousarray(a).tofile(f)
            for rep in range(5 if design == "ours" else 1):
                lines, peak = run([native, "bench", rows, cols, 3, "block", "1,-1", pairs, *files], {})
                records += [{**x, "rep": rep, **({"process_peak_mb": peak} if x.get("header") else {})} for x in lines]
            for f in files:
                f.unlink()
        else:
            reps = 5 if side == "full" else 20
            if design in ("key", "hash"):
                cmd = [zkgrid, "-design", design, "-full-cols", C, "-r0", r0, "-c0", c0, "-rows", rows, "-cols", cols,
                       "-pairs", pairs, "-verifies", reps, sst, p90]
                env = {}
            else:
                cmd = [starkgrid, C, r0, c0, rows, cols, pairs, 1, -1, 0, sst, p90]
                fri = {"fast": ("1", "90"), "small": ("3", "30")}[design]
                env = {"BLOWUP": fri[0], "QUERIES": fri[1], "POW": "16", "VERIFIES": str(reps)}
            records, peak = run(cmd, env)
            records[0]["process_peak_mb"] = peak
        records[0]["valid"] = round(float(valid.mean()), 4)
        assert sum(not x.get("header") for x in records) == (150 if design == "ours" else 30)
        dest.write_text("".join(json.dumps(x) + "\n" for x in records))
        print(job, "done", flush=True)


if __name__ == "__main__":
    main()
