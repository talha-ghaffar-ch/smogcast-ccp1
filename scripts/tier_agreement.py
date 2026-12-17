#!/usr/bin/env python3
"""tier_agreement.py -- do two grid resolutions lead to the same district decisions?

Usage:  python scripts/tier_agreement.py coarse.txt fine.txt [label]

Both files are solver outputs (one line per member and hour). For every
(member, hour) present in both files and every district it compares the
decisions "district mean > 150", "district mean > 250", "district max > 150"
and "district max > 250", and reports how often the two tiers agree, plus
the typical difference in district means. This is the test behind our
assumption A1 (a tier is accurate enough if its decisions agree with the next
finer tier in at least 95% of district-hours).
"""
import statistics
import sys


def load(path):
    rows = {}
    for line in open(path):
        if line.startswith("#") or not line.strip():
            continue
        f = line.split()
        rows[(int(f[0]), int(f[1]))] = [float(x) for x in f[2:21]]
    return rows


def main():
    if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(2)
    a, b = load(sys.argv[1]), load(sys.argv[2])
    label = sys.argv[3] if len(sys.argv) > 3 else f"{sys.argv[1]} vs {sys.argv[2]}"
    keys = sorted(set(a) & set(b))
    tests = {"mean>150": (0, 150.0), "mean>250": (0, 250.0), "max>150": (9, 150.0), "max>250": (9, 250.0)}
    print(f"{label}: {len(keys)} common (member, hour) rows, {len(keys) * 9} district-hours")
    for name, (off, tau) in tests.items():
        agree = sum((a[k][off + d] > tau) == (b[k][off + d] > tau) for k in keys for d in range(9))
        yes_a = sum(a[k][off + d] > tau for k in keys for d in range(9))
        yes_b = sum(b[k][off + d] > tau for k in keys for d in range(9))
        print(f"  {name:9s} agree {100 * agree / (9 * len(keys)):6.2f}%   "
              f"(true in coarse {yes_a}, in fine {yes_b})")
    rel = [abs(a[k][d] - b[k][d]) / b[k][d] for k in keys for d in range(9)]
    relmax = [abs(a[k][9 + d] - b[k][9 + d]) / b[k][9 + d] for k in keys for d in range(9)]
    print(f"  district mean: median relative difference {100 * statistics.median(rel):.2f}%, "
          f"largest {100 * max(rel):.2f}%")
    print(f"  district max:  median relative difference {100 * statistics.median(relmax):.2f}%, "
          f"largest {100 * max(relmax):.2f}%")


if __name__ == "__main__":
    main()
