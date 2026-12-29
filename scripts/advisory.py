#!/usr/bin/env python3
"""advisory.py -- turn the forecast files into district decisions (R3, R5, R7, A3.3).

Usage:  python scripts/advisory.py        (after "run_phase3.py product")

It reads the recommended forecast (tier L, 32 members) and the same forecast on
tiers M and XL, checks the format of the R5 output files, and answers:
  1. How many of the 32 members put a district above 150 or 250 ug/m3?
  2. Which advice follows from our rule (assumption A4 of Phase 1)?
       CLOSE  if at least half of the members have the district mean above 250
       WARN   if at least half of the members have it above 150
  3. Does the advice change with 16 members, other cut-offs or another grid?
Writes districts.csv, advisory.txt and tier_agreement.txt in results/phase3/.
"""
import csv
import os
import statistics
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "phase3")
RUNS = os.path.join(ROOT, "build", "phase3")
FORECAST = os.path.join(OUT, "product", "forecast")
NAMES = ["South-West", "South", "South-East", "West", "Centre", "East", "North-West", "North", "North-East"]
DAY1, DAY2 = range(1, 25), range(25, 49)               # forecast hours


def load(path):
    """rows[member, hour] = the 23 numbers of one line: 9 means, 9 maxima, exposure, 4 counts."""
    rows = {}
    for line in open(path):
        if not line.startswith("#"):
            f = line.split()
            rows[int(f[0]), int(f[1])] = [float(x) for x in f[2:]]
    return rows


def members_above(rows, district, hours, limit, members=32):
    """How many members have the district mean above the limit in at least one hour?"""
    return sum(any(rows[m, h][district] > limit for h in hours) for m in range(members))


def advice(rows, district, hours, members=32, cutoff=0.5):
    if members_above(rows, district, hours, 250, members) >= cutoff * members:
        return "CLOSE"
    if members_above(rows, district, hours, 150, members) >= cutoff * members:
        return "WARN"
    return "none"


def check_r5(say):
    """Are all four R5 products there, complete and in range?"""
    stats = [l.split() for l in open(FORECAST + ".txt") if l[0] != "#"]
    ok1 = len(stats) == 32 * 48 and all(len(f) == 25 for f in stats)
    hot = [l.split() for l in open(FORECAST + "_hotspots.txt") if l[0] != "#"]
    ok2 = len(hot) == 32 * 48 * 20 and all(1 <= int(f[3]) <= 1200 and 1 <= int(f[4]) <= 1200 for f in hot)
    grid = [[float(x) for x in l.split(",")] for l in open(FORECAST + "_map.csv")]
    ok3 = len(grid) == 120 and all(len(r) == 120 and all(0 <= x <= 1 for x in r) for r in grid)
    say(f"R5 check: {'PASS' if ok1 else 'FAIL'}  hourly district statistics and exposure, {len(stats)} lines of 25 fields")
    say(f"          {'PASS' if ok2 else 'FAIL'}  top-20 hotspots, {len(hot)} lines")
    say(f"          {'PASS' if ok3 else 'FAIL'}  1 km probability map, 120 x 120 values from 0 to 1")
    return ok1 and ok2 and ok3


def main():
    lines = []

    def say(text=""):
        lines.append(text)
        print(text)

    ok = check_r5(say)
    L = load(FORECAST + ".txt")
    other = {t: load(p) for t, p in (("M", os.path.join(RUNS, "M_omp.txt")), ("XL", os.path.join(RUNS, "XL_cuda.txt")))
             if os.path.exists(p)}

    table = []
    for d in range(9):
        row = {"district": d, "name": NAMES[d]}
        for day, hours in (("day1", DAY1), ("day2", DAY2)):
            peaks = sorted(max(L[m, h][d] for h in hours) for m in range(32))
            row[day + "_above150"] = members_above(L, d, hours, 150)
            row[day + "_above250"] = members_above(L, d, hours, 250)
            row[day + "_peak_low"] = f"{peaks[0]:.0f}"
            row[day + "_peak_median"] = f"{statistics.median(peaks):.0f}"
            row[day + "_peak_high"] = f"{peaks[-1]:.0f}"
            row[day + "_advice"] = advice(L, d, hours)
            row[day + "_16members"] = advice(L, d, hours, members=16)
            row[day + "_cutoff30"] = advice(L, d, hours, cutoff=0.3)
            row[day + "_cutoff70"] = advice(L, d, hours, cutoff=0.7)
            for tier, rows in other.items():
                row[f"{day}_tier{tier}"] = advice(rows, d, hours)
        table.append(row)
    with open(os.path.join(OUT, "districts.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, table[0].keys())
        w.writeheader()
        w.writerows(table)

    for day, title in (("day1", "HOURS 1-24"), ("day2", "HOURS 25-48")):
        say(f"\n{title}: members (of 32) with the district mean above the limit, and the advice")
        say(f"{'district':11s} >150 >250  peak mean low/median/high  advice  16 members  cut-off 30%/70%  "
            + "  ".join("tier " + t for t in other))
        for r in table:
            say(f"{r['name']:11s} {r[day + '_above150']:4d} {r[day + '_above250']:4d}  "
                f"{r[day + '_peak_low']:>8s} /{r[day + '_peak_median']:>4s} /{r[day + '_peak_high']:>4s}       "
                f"{r[day + '_advice']:6s}  {r[day + '_16members']:10s}  "
                f"{r[day + '_cutoff30'] + '/' + r[day + '_cutoff70']:15s}  "
                + "  ".join(f"{r[f'{day}_tier{t}']:6s}" for t in other))
    with open(os.path.join(OUT, "advisory.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")

    # how often do two grids agree, hour by hour? (test of assumption A1, all 32 members)
    text = ""
    files = {"M": os.path.join(RUNS, "M_omp.txt"), "L": FORECAST + ".txt", "XL": os.path.join(RUNS, "XL_cuda.txt")}
    for a, b in (("M", "L"), ("L", "XL")):
        if os.path.exists(files[a]) and os.path.exists(files[b]):
            text += subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "tier_agreement.py"),
                                    files[a], files[b], f"{a} vs {b}"], capture_output=True, text=True).stdout
    with open(os.path.join(OUT, "tier_agreement.txt"), "w") as f:
        f.write(text)
    print("\n" + text)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
