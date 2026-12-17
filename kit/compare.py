#!/usr/bin/env python3
"""compare.py ref.txt test.txt [rtol] -- CCP-1 SmogCast verification oracle, v1.1.

Every SmogCast program writes one line per (member, hour):
    m h mean_0..mean_8 max_0..max_8 exposure exc150 exc250 border150 border250
and a last line "# prob_sum N" (the reference adds "border B").

PASS requires all of:
  - the same set of (member, hour) rows, each with 23 fields;
  - every mean, maximum and exposure finite and within rtol of the reference:
        |test - ref| <= rtol * |ref|          (default rtol = 1e-9);
  - each exceedance count within the reference's borderline count for that
    hour (cells with |C - tau| < 1e-6 may fall on either side);
  - prob_sum within the reference's border count (0 in the published files,
    so it must match exactly).
Exit status: 0 = PASS, 1 = FAIL, 2 = a file cannot be read.

v1.1 changes: NaN and infinite values now fail (in v1.0 they passed); missing
or extra rows give a clear message instead of a traceback; the worst value is
located; prob_sum may differ by the reference's border count.
"""
import math
import sys

NAMES = ([f"mean[d{d}]" for d in range(9)] + [f"max[d{d}]" for d in range(9)]
         + ["exposure"])


def load(path):
    rows, prob, border = {}, None, 0
    try:
        lines = open(path).read().splitlines()
    except OSError as e:
        print(f"cannot read {path}: {e}")
        sys.exit(2)
    for k, line in enumerate(lines, 1):
        if not line.strip():
            continue
        f = line.split()
        if line.startswith("#"):
            if len(f) >= 3 and f[1] == "prob_sum":
                prob = int(f[2])
                if len(f) >= 5 and f[3] == "border":
                    border = int(f[4])
            continue
        if len(f) != 25:
            print(f"{path}, line {k}: {len(f)} fields, expected 25 (m, h and 23 values)")
            sys.exit(1)
        rows[(int(f[0]), int(f[1]))] = f[2:]
    return rows, prob, border


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    ref, pr, pborder = load(sys.argv[1])
    tst, pt, _ = load(sys.argv[2])
    rtol = float(sys.argv[3]) if len(sys.argv) > 3 else 1e-9
    fails = []

    missing = sorted(set(ref) - set(tst))
    extra = sorted(set(tst) - set(ref))
    if missing or extra:
        if missing:
            fails.append(f"{len(missing)} (member, hour) rows missing, first {missing[0]}")
        if extra:
            fails.append(f"{len(extra)} unexpected rows, first {extra[0]}")

    worst, where, bad, nonfinite = 0.0, None, 0, 0
    cbad, cfirst = 0, None
    for key in sorted(set(ref) & set(tst)):
        a, b = ref[key], tst[key]
        for c in range(19):
            x, y = float(a[c]), float(b[c])
            if not math.isfinite(y):
                nonfinite += 1
                bad += 1
                where = where or (key, NAMES[c], y, x)
                continue
            e = abs(x - y) / max(abs(x), 1e-30)
            if e > worst:
                worst, where = e, (key, NAMES[c], y, x)
            if not (e <= rtol):
                bad += 1
        for t in range(2):
            if abs(int(a[19 + t]) - int(b[19 + t])) > int(a[21 + t]):
                cbad += 1
                if cfirst is None:
                    cfirst = (key, (150, 250)[t], int(b[19 + t]), int(a[19 + t]), int(a[21 + t]))

    print(f"rows: reference {len(ref)}, yours {len(tst)}; rtol {rtol:.0e}")
    if where:
        (m, h), name, y, x = where
        print(f"worst relative error {worst:.2e} at member {m}, hour {h}, {name}: yours {y!r}, reference {x!r}")
    if nonfinite:
        fails.append(f"{nonfinite} values are NaN or infinite")
    if bad - nonfinite > 0:
        fails.append(f"{bad - nonfinite} values outside the tolerance")
    if cbad:
        (m, h), tau, yc, xc, bd = cfirst
        fails.append(f"{cbad} exceedance counts differ; first: member {m}, hour {h}, "
                     f"C > {tau}: yours {yc}, reference {xc} (borderline cells {bd})")
    if pt is None:
        fails.append("no '# prob_sum' line in your file")
    elif pr is not None and abs(pr - pt) > pborder:
        fails.append(f"prob_sum: yours {pt}, reference {pr} (allowed difference {pborder}); "
                     "check that the 48-hour peak is taken over the 48 end-of-hour fields")
    if pr is not None and pt is not None:
        print(f"prob_sum: yours {pt}, reference {pr}")

    for f in fails:
        print("FAIL:", f)
    print("RESULT:", "FAIL" if fails else "PASS")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
