#!/usr/bin/env python3
"""bench.py -- repeat a SmogCast run and record its timings.

Usage:
  python scripts/bench.py LABEL REPS BINARY n M [extra solver options ...]
  e.g.  python scripts/bench.py S_official 5 ./smog_serial 120 32

Method (the same for every timing we report):
  * one warm-up run first, not recorded (loads the binary and the page cache);
  * then REPS timed runs, one after another, nothing else heavy running;
  * the solver times itself with clock_gettime(CLOCK_MONOTONIC) and prints one
    TIMING line: total = the fixed timed region (first member's set-up to the
    closed output file), split into init, host, stencil, reduce and output;
  * we report the minimum and, beside it, the median and the maximum.

The runs of LABEL replace any earlier runs with the same label in
results/phase1/timings_raw.csv, and its summary row is rewritten in
results/phase1/timings_summary.csv. File arguments inside the repository are
recorded relative to it.
"""
import csv
import datetime
import os
import re
import statistics
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results", "phase1")
FIELDS = ["total", "init", "host", "stencil", "reduce", "output", "ns_per_update"]


def run_once(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"run failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr}")
    line = [l for l in p.stderr.splitlines() if l.startswith("TIMING")][-1]
    kv = dict(re.findall(r'(\w+)=("[^"]*"|\S+)', line))
    return {k: v.strip('"') for k, v in kv.items()}


def main():
    if len(sys.argv) < 6:
        print(__doc__)
        sys.exit(2)
    label, reps, binary, n, m = sys.argv[1:6]
    extra = sys.argv[6:]
    if not reps.isdigit() or int(reps) < 1:
        sys.exit(f"REPS must be a positive whole number, not '{reps}'")
    reps = int(reps)
    if not os.path.exists(binary) and not os.path.exists(binary + ".exe"):
        sys.exit(f"{binary} not found: build first (mingw32-make all on Windows, make all on Linux)")
    shown = " ".join(os.path.relpath(a, ROOT).replace(os.sep, "/")
                     if os.path.isabs(a) and a.startswith(ROOT) else a for a in extra)
    os.makedirs(RES, exist_ok=True)
    scratch = os.path.join(RES, "bench_out.txt")
    cmd = [binary, n, m, scratch] + extra

    if os.environ.get("BENCH_WARMUP", "1") != "0":   # skipped only for the long XL run
        print(f"[{label}] warm-up: {' '.join(cmd)}", flush=True)
        run_once(cmd)
    runs = []
    for r in range(reps):
        t = run_once(cmd)
        runs.append(t)
        print(f"[{label}] rep {r + 1}/{reps}: total {float(t['total']):.3f} s "
              f"(stencil {float(t['stencil']):.3f}, host {float(t['host']):.3f}, "
              f"reduce {float(t['reduce']):.3f}, output {float(t['output']):.3f})", flush=True)

    raw = os.path.join(RES, "timings_raw.csv")
    header = ["label", "rep", "when", "n", "M", "hours", "args"] + FIELDS \
        + ["timer_res", "timer_tick", "prob_sum", "flags", "cc"]
    old = []
    if os.path.exists(raw):
        with open(raw, newline="") as f:
            old = [r for r in csv.reader(f)][1:]
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with open(raw, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(r for r in old if r and r[0] != label)    # a re-run replaces its label
        for r, t in enumerate(runs, 1):
            w.writerow([label, r, stamp, t["n"], t["M"], t["hours"], shown]
                       + [t[k] for k in FIELDS]
                       + [t["timer_res"], t["timer_tick"], t["prob_sum"], t["flags"], t["cc"]])

    summ = os.path.join(RES, "timings_summary.csv")
    rows = []
    if os.path.exists(summ):
        with open(summ, newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["label"] != label]
    row = {"label": label, "n": runs[0]["n"], "M": runs[0]["M"], "hours": runs[0]["hours"],
           "args": shown, "reps": reps, "flags": runs[0]["flags"]}
    for k in FIELDS:
        vals = sorted(float(t[k]) for t in runs)
        row[k + "_min"] = f"{vals[0]:.6f}"
        row[k + "_median"] = f"{statistics.median(vals):.6f}"
        row[k + "_max"] = f"{vals[-1]:.6f}"
    rows.append(row)
    cols = list(row.keys())
    with open(summ, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    tot = sorted(float(t["total"]) for t in runs)
    print(f"[{label}] total: min {tot[0]:.3f} s, median {statistics.median(tot):.3f} s, "
          f"max {tot[-1]:.3f} s over {reps} runs")
    os.remove(scratch)


if __name__ == "__main__":
    main()
