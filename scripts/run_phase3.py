#!/usr/bin/env python3
"""run_phase3.py -- every Phase 3 measurement (A3.1, A3.2 and the runs for A3.3).

Usage:  python scripts/run_phase3.py [step ...]      default: all steps, in this order
        (build first with "mingw32-make phase3"; nothing else heavy may be running)

  probe      memory speed and barrier cost of this PC (tools/probe.c)
  compare    each version before and after its optimisation
  gpulimit   the GPU time steps with and without fused multiply-add
  blocksize  OpenMP cache blocking with different numbers of steps per block
  strong     tier L on 1 to 12 threads or processes
  weak       the same number of cells per thread or process (1200 x 1200)
  members    CUDA with 1 to 32 members
  quicklook  the 1 km run with every version, measured from outside the program
  product    the complete 48-hour forecasts, with all output files

Method: one warm-up run per setting, then 5 timed runs. The settings that are
compared take turns (before, after, before, after, ...), so a slow moment of the
PC cannot favour one of them. We report the fastest run and the median.
Results: results/phase3/<step>.csv, and every single run in <step>_raw.csv.
"""
import csv
import os
import re
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from run_tests import command, exe        # noqa: E402  same way to start a version

OUT = os.path.join(ROOT, "results", "phase3")
TMP = os.path.join(ROOT, "build", "phase3")            # not kept in Git
PRODUCT = os.path.join(OUT, "product")                 # the recommended forecast
REPS = 5
PARTS = ["total", "init", "host", "copy", "stencil", "halo", "reduce", "output", "wall"]
N = {"S": 120, "M": 480, "L": 1200, "XL": 2400}
HEAD = ["version", "workers", "n", "members", "hours", "options"]


def need(program):
    if not os.path.exists(exe(program)):
        sys.exit(f"{program} is not built yet; mingw32-make phase3 builds everything and then starts all steps")


def one_run(version, workers, n, M, hours, options="", folder=TMP, name="run"):
    """Run once; return the times in PARTS. wall is measured from outside."""
    args = [n, M, os.path.join(folder, name + ".txt"), "--hours", hours]
    for word in options.split():               # @x means: the file x of this run
        args.append(os.path.join(folder, name + word[1:]) if word[0] == "@" else word)
    cmd, env = command(version, workers, args)
    need("smog_" + version.strip("+"))
    t0 = time.perf_counter()
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    wall = time.perf_counter() - t0
    line = next((l for l in p.stderr.splitlines() if l.startswith("TIMING")), None)
    if p.returncode != 0 or line is None:
        sys.exit(f"run failed: {' '.join(cmd)}\n{p.stderr}")
    values = dict(re.findall(r"(\w+)=([\d.eE+-]+)", line), wall=wall)
    return [float(values.get(part, 0)) for part in PARTS]      # serial has no halo


def save(name, head, rows):
    with open(os.path.join(OUT, name + ".csv"), "w", newline="") as f:
        csv.writer(f).writerows([head] + rows)


def measure(step, groups, reps=REPS):
    """groups: lists of settings (version, workers, n, M, hours, options) that take turns."""
    table, raw = [], []
    for group in groups:
        times = {s: [] for s in group}
        for r in range(reps + 1):
            for s in group:
                t = one_run(*s)
                if r > 0:                                   # round 0 is the warm-up
                    times[s].append(t)
                    raw.append(list(s) + [r] + [f"{x:.6f}" for x in t])
        for s in group:
            totals = [t[0] for t in times[s]]
            best = times[s][totals.index(min(totals))]
            table.append(list(s) + [f"{statistics.median(totals):.4f}"] + [f"{x:.4f}" for x in best])
            print(f"{step:9s} {s[0]:7s} x{s[1]:<2d} n={s[2]:<5d} M={s[3]:<2d} {s[4]:2d} h {s[5]:12s} "
                  f"min {best[0]:8.3f} s  median {statistics.median(totals):8.3f} s", flush=True)
    save(step, HEAD + ["total_median"] + PARTS, table)      # PARTS: from the fastest run
    save(step + "_raw", HEAD + ["rep"] + PARTS, raw)


def probe():
    need("probe")
    text = subprocess.run([exe("probe")], capture_output=True, text=True, check=True).stdout
    with open(os.path.join(OUT, "probe.csv"), "w") as f:
        f.write(text)
    print(text)


def compare():
    """Same program, switch off and on. CUDA needs many members, because its
    optimisation shares work between members; CPU runs are those of Phase 2."""
    cpu = [("S", 32, 48), ("M", 4, 48), ("L", 1, 12), ("XL", 1, 2)]
    gpu = [("S", 32, 48), ("M", 32, 6), ("L", 32, 2), ("XL", 32, 1)]
    measure("compare",
            [[(v + s, 6, N[t], M, h, "") for s in ("", "+")] for v in ("omp", "mpi") for t, M, h in cpu]
            + [[("cuda" + s, 1, N[t], M, h, "") for s in ("", "+")] for t, M, h in gpu])


def gpulimit():
    measure("gpulimit", [[(v, 1, N[t], 1, h, "") for v in ("cuda", "cuda_fma")]
                         for t, h in (("L", 12), ("XL", 2))])


def blocksize():
    measure("blocksize", [[("omp", 6, N[t], 1, h, f"--block {K}") for K in (1, 2, 4, 6, 8, 12)]
                          for t, h in (("L", 6), ("XL", 1))])


def strong():
    measure("strong", [[(v, p, N["L"], 1, 6, "") for v in ("omp", "omp+", "mpi") if (v, p) != ("mpi", 12)]
                       for p in (1, 2, 4, 6, 12)])


def weak():
    """p x 1200 x 1200 cells in total. The number of steps per hour grows with the
    grid, so the report compares the time per step."""
    measure("weak", [[(v, p, n, 1, 1, "") for v in ("omp", "omp+", "mpi")]
                     for p, n in ((1, 1200), (2, 1697), (4, 2400), (6, 2940))])


def members():
    measure("members", [[("cuda" + s, 1, N["L"], M, 2, "") for s in ("", "+")] for M in (1, 4, 16, 32)])


def quicklook():
    all_files = "--hotspots @_hotspots.txt --probmap @_map.csv"
    measure("quicklook", [[(v, w, N["S"], M, 48, all_files) for v, w in
                           (("serial", 1), ("omp+", 6), ("mpi", 6), ("cuda+", 1))] for M in (1, 32)])


def product():
    """The complete forecasts. The recommended one runs 5 times, because R1 is
    judged by the slowest of 5 runs; the others take long and run once."""
    all_files = "--hotspots @_hotspots.txt --probmap @_map.csv"
    os.makedirs(PRODUCT, exist_ok=True)
    rows = []
    for tier, version, workers, reps in (("M", "omp+", 6, 1), ("L", "cuda+", 1, 5), ("L", "omp+", 6, 1),
                                         ("XL", "cuda+", 1, 1), ("L", "serial", 1, 1)):
        folder = PRODUCT if (tier, version) == ("L", "cuda+") else TMP
        name = "forecast" if folder == PRODUCT else f"{tier}_{version.strip('+')}"
        for r in range(reps):
            t = one_run(version, workers, N[tier], 32, 48, all_files, folder, name)
            rows.append([version, workers, N[tier], 32, 48, tier, r + 1] + [f"{x:.3f}" for x in t])
            print(f"product   {tier} x 32 members, {version} x{workers}: {t[-1]:.1f} s", flush=True)
            save("product", HEAD[:-1] + ["tier", "rep"] + PARTS, rows)


def main():
    steps = [probe, compare, gpulimit, blocksize, strong, weak, members, quicklook, product]
    names = {s.__name__: s for s in steps}
    chosen = sys.argv[1:] or list(names)
    if any(c not in names for c in chosen):
        sys.exit(__doc__)
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "platform_info.py"),
                    os.path.join(OUT, "platform.txt")], check=True)
    for c in chosen:
        names[c]()


if __name__ == "__main__":
    main()
