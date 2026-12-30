#!/usr/bin/env python3
"""run_phase1.py -- reproduce every Phase 1 result with one command.

Usage (after building with `mingw32-make phase1` on Windows or `make phase1` on Linux):
  python scripts/run_phase1.py [step ...]
Steps, in order (default: all of them):
  platform   record machine and toolchain          -> results/phase1/platform.txt
  verify     reference test on S and M, 4 builds   -> results/phase1/verify/
  bandwidth  memory-bandwidth probe                -> results/phase1/bwbench.txt
  bench      timing runs, >= 5 repetitions         -> results/phase1/timings_*.csv
  profile    gprof function profile of S and M     -> results/phase1/profile/
  selfcheck  L and XL: optimised vs portable build -> results/phase1/selfcheck/
  xl48       one full 48-hour XL member            -> results/phase1/timings_*.csv
  model      work/memory model, Amdahl bounds      -> results/phase1/model.txt
  agreement  do coarser tiers give the same district decisions (assumption A1)?
                                                   -> results/phase1/tier_agreement_*.txt
Total time on our laptop: about 32 minutes, a quarter of it the 48-hour XL run.
The agreement step needs the outputs of the verify and selfcheck steps.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = ".exe" if os.name == "nt" else ""
PY = sys.executable
RES = os.path.join(ROOT, "results", "phase1")


def b(name):
    return os.path.join(ROOT, name + EXE)


def short(c):
    """Show paths inside the repository relative to it, everything else as is."""
    return os.path.relpath(c, ROOT) if os.path.isabs(c) and c.startswith(ROOT) else c


def run(cmd, **kw):
    print("$", " ".join(short(c) for c in cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def step_platform():
    run([PY, os.path.join(ROOT, "scripts", "platform_info.py")])


def step_verify():
    run([PY, os.path.join(ROOT, "scripts", "verify.py")])


def step_selfcheck():
    """No reference file exists for L and XL. We check instead that two builds
    that round differently (fused multiply-add on, vectorised, against -O2 with
    no fusion) agree to the same 1e-9 test and are free of NaN, using the
    instructor's compare.py."""
    out = os.path.join(RES, "selfcheck")
    os.makedirs(out, exist_ok=True)
    for tier, n, extra in (("L", "1200", []), ("XL", "2400", ["--hours", "4"])):
        files = []
        for exe in ("smog_serial_fma", "smog_serial_O2"):
            f = os.path.join(out, f"{exe}_{tier}.txt")
            run([b(exe), n, "1", f, *extra], stderr=subprocess.DEVNULL)
            files.append(f)
        with open(os.path.join(out, f"compare_{tier}.log"), "w") as log:
            log.write(f"{tier}: 1 member, {'48 h' if not extra else '4 h'}; "
                      "-O3 -march=native -ffp-contract=fast (FMA) vs -O2 (no FMA)\n")
            log.flush()
            subprocess.run([PY, os.path.join(ROOT, "kit", "compare.py"), files[1], files[0]],
                           stdout=log, stderr=subprocess.STDOUT)
        print(open(os.path.join(out, f"compare_{tier}.log")).read())


def step_bandwidth():
    with open(os.path.join(RES, "bwbench.txt"), "w") as f:
        run([b("bwbench")], stdout=f)
    print(open(os.path.join(RES, "bwbench.txt")).read())


def step_bench():
    bench = os.path.join(ROOT, "scripts", "bench.py")
    plan = [  # label, reps, binary, n, M, extra
        ("S_n120_M32", 5, "smog_serial", "120", "32", []),
        ("M_n480_M4", 5, "smog_serial", "480", "4", []),
        ("L_n1200_M1", 5, "smog_serial", "1200", "1", []),
        ("XL_n2400_M1_4h", 5, "smog_serial", "2400", "1", ["--hours", "4"]),
        ("S_n120_M32_O2", 5, "smog_serial_O2", "120", "32", []),
        ("S_n120_M32_O0", 5, "smog_serial_O0", "120", "32", []),
        ("S_n120_M32_fullproduct", 5, "smog_serial", "120", "32",
         ["--hotspots", os.path.join(RES, "hotspots_S.txt"), "--probmap", os.path.join(RES, "probmap_S.csv")]),
    ]
    for label, reps, exe, n, m, extra in plan:
        run([PY, bench, label, str(reps), b(exe), n, m, *extra])


def step_xl48():
    """One full 48-hour XL member (about 8.5 minutes), a single run with no
    warm-up: it checks that the 5-repetition 4-hour XL timing extrapolates."""
    env = dict(os.environ, BENCH_WARMUP="0")
    run([PY, os.path.join(ROOT, "scripts", "bench.py"), "XL_n2400_M1_48h", "1",
         b("smog_serial"), "2400", "1"], env=env)


def step_profile():
    out = os.path.join(RES, "profile")
    os.makedirs(out, exist_ok=True)
    gprof = shutil.which("gprof")
    for tier, n, m in (("S", "120", "32"), ("M", "480", "4")):
        run([b("smog_serial_pg"), n, m, os.path.join(out, f"pg_{tier}.txt")], cwd=out,
            stderr=subprocess.DEVNULL)
        if gprof:
            with open(os.path.join(out, f"gprof_{tier}.txt"), "w") as f:
                run([gprof, "-b", "-p", b("smog_serial_pg"), os.path.join(out, "gmon.out")], stdout=f)
            print(open(os.path.join(out, f"gprof_{tier}.txt")).read()[:2500])
        os.remove(os.path.join(out, f"pg_{tier}.txt"))


def step_agreement():
    """Compare the district decisions of S against M (members 0-3), M against
    L and S against L (member 0), using outputs the verify and selfcheck steps
    leave in results/phase1/."""
    S = os.path.join(RES, "verify", "smog_serial_S.txt")
    M = os.path.join(RES, "verify", "smog_serial_M.txt")
    L = os.path.join(RES, "selfcheck", "smog_serial_O2_L.txt")
    for f in (S, M, L):
        if not os.path.exists(f):
            sys.exit(f"{short(f)} is missing: run the verify and selfcheck steps first")
    for a, b2, ta, tb in ((S, M, "S", "M"), (M, L, "M", "L"), (S, L, "S", "L")):
        with open(os.path.join(RES, f"tier_agreement_{ta}_{tb}.txt"), "w") as f:
            run([PY, os.path.join(ROOT, "scripts", "tier_agreement.py"), a, b2, f"{ta} vs {tb}"], stdout=f)
        print(open(os.path.join(RES, f"tier_agreement_{ta}_{tb}.txt")).read())


STEPS = {"platform": step_platform, "verify": step_verify, "bandwidth": step_bandwidth,
         "bench": step_bench, "profile": step_profile, "selfcheck": step_selfcheck,
         "xl48": step_xl48, "model": lambda: run([PY, os.path.join(ROOT, "scripts", "model.py")]),
         "agreement": step_agreement}

if __name__ == "__main__":
    asked = sys.argv[1:]
    if any(a in ("-h", "--help") for a in asked):
        print(__doc__)
        sys.exit(0)
    unknown = [a for a in asked if a not in STEPS]
    if unknown:
        print(f"unknown step: {' '.join(unknown)}\n{__doc__}")
        sys.exit(2)
    steps = asked or list(STEPS)
    missing = [n for n in ("smog_serial", "smog_serial_fma", "smog_serial_O2", "smog_serial_O0", "smog_serial_pg", "bwbench")
               if not os.path.exists(b(n))]
    if missing and set(steps) - {"platform", "model", "agreement"}:          # stop before any result file is replaced
        sys.exit("not built yet: " + ", ".join(missing) + "\nbuild first: mingw32-make phase1 (Linux: make phase1)")
    for s in steps:
        print(f"===== {s} =====", flush=True)
        STEPS[s]()
