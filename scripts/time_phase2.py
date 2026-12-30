#!/usr/bin/env python3
"""time_phase2.py -- time the serial, OpenMP, MPI and CUDA versions on this PC.

Usage:  python scripts/time_phase2.py        (nothing else heavy may be running)

Same method as Phase 1: one warm-up run that is not recorded, then 5 timed runs.
We report the minimum and, beside it, the median. Every program times itself and
prints one TIMING line. The speedup is the serial minimum divided by the parallel
minimum, both from this script, so both come from the same machine.
Writes timings_raw.csv, timings.csv and platform.txt in results/phase2/.
"""
import csv
import os
import re
import statistics
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from run_tests import OUT, TMP, command, exe, testable        # noqa: E402  same way to start a version

REPS = 5
# Every hour is the same amount of work, so 12 and 2 hours are enough for L and XL.
RUNS = [  # tier, n, members, hours
    ("S", 120, 32, 48), ("M", 480, 4, 48), ("L", 1200, 1, 12), ("XL", 2400, 1, 2)]
VERSIONS = [("serial", 1), ("omp", 6), ("omp", 12), ("mpi", 6), ("cuda", 1)]
PARTS = ["total", "init", "host", "stencil", "halo", "reduce", "output"]


def one_run(version, workers, n, M, hours):
    cmd, env = command(version, workers, [n, M, os.path.join(TMP, "time.txt"), "--hours", hours])
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    line = next((l for l in p.stderr.splitlines() if l.startswith("TIMING")), None)
    if p.returncode != 0 or line is None:
        sys.exit(f"run failed: {' '.join(cmd)}\n{p.stderr}")
    values = dict(re.findall(r"(\w+)=([\d.eE+-]+)", line))
    return [float(values.get(part, 0)) for part in PARTS]      # serial prints no halo


def main():
    if not os.path.exists(exe("smog_serial")):         # stop before any result file is replaced
        sys.exit("the programs are not built yet; build them with mingw32-make (Linux: make)")
    here = ["serial"] + testable()
    os.makedirs(OUT, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "platform_info.py"),
                    os.path.join(OUT, "platform.txt")], check=True)
    raw, table = [], []
    for tier, n, M, hours in RUNS:
        serial_min = None
        for version, workers in VERSIONS:
            if version not in here:
                continue
            one_run(version, workers, n, M, hours)                             # warm-up
            runs = [one_run(version, workers, n, M, hours) for _ in range(REPS)]
            raw += [[tier, n, M, hours, version, workers, r + 1] + t for r, t in enumerate(runs)]
            totals = [t[0] for t in runs]
            best = runs[totals.index(min(totals))]             # the fastest run
            serial_min = serial_min or best[0]
            table.append([tier, n, M, hours, version, workers, f"{best[0]:.3f}",
                          f"{statistics.median(totals):.3f}", f"{serial_min / best[0]:.2f}"]
                         + [f"{x:.3f}" for x in best[1:]])
            print(f"{tier:2s} {version:6s} workers={workers:<2d} min {best[0]:8.3f} s  "
                  f"median {statistics.median(totals):8.3f} s  speedup {serial_min / best[0]:.2f}",
                  flush=True)
    head = ["tier", "n", "members", "hours", "version", "workers"]
    with open(os.path.join(OUT, "timings_raw.csv"), "w", newline="") as f:
        csv.writer(f).writerows([head + ["rep"] + PARTS] + raw)
    with open(os.path.join(OUT, "timings.csv"), "w", newline="") as f:
        csv.writer(f).writerows([head + ["total_min", "total_median", "speedup"] + PARTS[1:]] + table)


if __name__ == "__main__":
    main()
