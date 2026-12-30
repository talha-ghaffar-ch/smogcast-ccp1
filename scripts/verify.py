#!/usr/bin/env python3
"""verify.py -- the serial-baseline gate (A1.3), run with the instructor's oracle.

Usage:  python scripts/verify.py [binary ...]      (default: the four builds)

For every build it runs tier S (n = 120, 32 members) and tier M (n = 480,
4 members), checks each output with kit/compare.py against the reference file
and saves compare.py's report in results/phase1/verify/. It then runs the in-place
(single-buffer) variant on tier S, which must FAIL: that is the evidence that
the stencil needs two grids. Exit status 0 only if every expected result holds.
It takes about 3.5 minutes on our laptop. The logs it rewrites include each
run's TIMING line, so they change on every run even when the results do not.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = ".exe" if os.name == "nt" else ""
OUT = os.path.join(ROOT, "results", "phase1", "verify")
TIERS = [("S", "120", "32", "ref_S_n120_M32.txt"), ("M", "480", "4", "ref_M_n480_M4.txt")]


def check(binary, tier, n, m, ref, extra=(), tag=""):
    name = f"{os.path.splitext(os.path.basename(binary))[0]}_{tier}{tag}"
    mine = os.path.join(OUT, f"{name}.txt")
    run = subprocess.run([binary, n, m, mine, *extra], capture_output=True, text=True)
    if run.returncode != 0:
        return name, "RUN FAILED", run.stderr
    cmp = subprocess.run([sys.executable, os.path.join(ROOT, "kit", "compare.py"),
                          os.path.join(ROOT, "kit", "reference", ref), mine],
                         capture_output=True, text=True)
    with open(os.path.join(OUT, f"{name}.log"), "w") as f:
        f.write(f"$ {os.path.basename(binary)} {n} {m} {os.path.basename(mine)} {' '.join(extra)}\n")
        f.write(run.stderr)
        f.write(f"$ python kit/compare.py kit/reference/{ref} {os.path.basename(mine)}\n")
        f.write(cmp.stdout)
    result = "PASS" if cmp.returncode == 0 else "FAIL"
    # compare.py prints no "worst" line when every value equals the reference
    worst = next((l for l in cmp.stdout.splitlines() if l.startswith("worst")),
                 "identical to the reference in every printed digit")
    return name, result, worst


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        sys.exit(0)
    os.makedirs(OUT, exist_ok=True)
    bins = sys.argv[1:] or [os.path.join(ROOT, b + EXE)
                            for b in ("smog_serial", "smog_serial_fma", "smog_serial_O2", "smog_serial_O0")]
    missing = [b for b in bins if not os.path.exists(b)]
    if missing:
        sys.exit("not built yet: " + ", ".join(os.path.basename(b) for b in missing)
                 + "\nbuild first: mingw32-make phase1 (Windows) or make phase1 (Linux)")
    ok = True
    lines = []
    for b in bins:
        for tier, n, m, ref in TIERS:
            name, res, info = check(b, tier, n, m, ref)
            ok &= res == "PASS"
            lines.append(f"{name:28s} {res:5s}  {info}")
            print(lines[-1], flush=True)
    # dependence evidence: the in-place update must fail the reference test
    name, res, info = check(bins[0], "S", "120", "32", "ref_S_n120_M32.txt",
                            ("--inplace",), "_inplace")
    ok &= res == "FAIL"
    lines.append(f"{name:28s} {res:5s}  (expected FAIL)  {info}")
    print(lines[-1])
    with open(os.path.join(OUT, "summary.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
        f.write("ALL EXPECTED RESULTS HOLD\n" if ok else "SOMETHING UNEXPECTED\n")
    print("ALL EXPECTED RESULTS HOLD" if ok else "SOMETHING UNEXPECTED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
