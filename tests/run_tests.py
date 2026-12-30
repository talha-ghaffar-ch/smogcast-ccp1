#!/usr/bin/env python3
"""run_tests.py -- the verification suite (A2.2), also used to re-verify Phase 3 (A3.2).

Usage:  python tests/run_tests.py [matrix] [errors] [determinism] [gputools]    default: all
        python tests/run_tests.py optimized
        (build first, with "mingw32-make" on Windows or "make" on Linux)

It runs five groups of tests (1 and 2 together are "matrix") and writes
results/phase2/:
  1. test matrix   every version x tiers S, M, L, XL x worker counts, including
                   7 and 11, which do not divide the grid       -> test_matrix.csv
  2. edge cases    tiny grids, one row per rank, more threads than rows, grids
                   that 3, 8 and 32 do not divide               -> test_matrix.csv
  3. error cases   wrong input must give a message and a non-zero exit code, not
                   a crash or a hang                            -> error_cases.txt
  4. determinism   the same run repeated 10 times               -> determinism.txt
  5. gputools      NVIDIA's compute-sanitizer looks for memory errors, leaks and
                   shared-memory races in the CUDA version      -> gpu_tools.txt
"optimized" repeats groups 1, 2, 4 and 5 with the Phase 3 optimisations switched on
and writes to results/phase3/.
(The race check of OpenMP and the deadlock check of MPI need Linux tools: see
tests/linux_checks.sh.)

How one run is judged (tolerance policy, see the Phase 2 report):
  a. kit/compare.py must print PASS with a relative tolerance of 1e-9, against
     the instructor's reference (S and M) or our serial baseline (other sizes);
  b. everything that does not depend on the order of a sum must be IDENTICAL to
     the serial baseline: maxima, counts, prob_sum, hotspots, probability map.
A run that takes longer than TIMEOUT seconds is stopped and reported as a hang.
"""
import csv
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.name == "nt"
OUT = os.path.join(ROOT, "results", "phase2")
TMP = os.path.join(ROOT, "build", "test_out")          # not kept in Git
REF = os.path.join(ROOT, "kit", "reference")
TIMEOUT = 900
# The Phase 3 switch of each version. "omp+" means smog_omp with its switch on.
OPTIMIZED = {"omp": ["--block", "6"], "mpi": ["--overlap", "1"], "cuda": ["--keepsource", "1"]}

TIERS = [  # name, n, members, hours, instructor's reference file, worker counts
    ("S",  120,  32, 48, "ref_S_n120_M32.txt", [1, 2, 4, 6, 7, 11, 12]),
    ("M",  480,  4,  48, "ref_M_n480_M4.txt",  [1, 2, 4, 6, 7, 11, 12]),
    ("L",  1200, 1,  6,  None,                 [1, 4, 6, 7]),
    ("XL", 2400, 1,  1,  None,                 [1, 4, 6, 7]),
]
EDGES = [  # what is special, n, members, hours, threads (OpenMP), ranks (MPI)
    ("smallest grid, one row per rank",       3,   1, 48, 12, 3),
    ("one row per rank",                      7,   3, 48, 7,  7),
    ("3, 8 and 32 do not divide the grid",    121, 2, 48, 7,  7),
    ("unequal districts, one member, 1 hour", 100, 1, 1,  6,  6),
]


def exe(name):
    return os.path.join(ROOT, name + (".exe" if WIN else ""))


def testable():
    """The parallel versions that can run on this computer. Prints why a version cannot."""
    os.makedirs(TMP, exist_ok=True)
    found = []
    for v in ("omp", "mpi", "cuda"):
        reason = ""
        if not os.path.exists(exe("smog_" + v)):
            reason = "it is not built"
        elif v == "mpi" and not shutil.which("mpiexec"):
            reason = "mpiexec is not installed or not on the PATH"
        elif v == "cuda":                              # its first CUDA call fails without a card
            p = subprocess.run([exe("smog_cuda"), "3", "1", os.path.join(TMP, "probe.txt"), "--hours", "1"],
                               capture_output=True, text=True, timeout=TIMEOUT)
            if "cudaGetDeviceProperties" in p.stderr:
                reason = p.stderr.strip().split(" failed: ")[-1]
        if reason:
            print(f"NOT TESTED: {v}, because {reason}")
        else:
            found.append(v)
    return found


def command(version, workers, args):
    """The command line and the environment that start one version."""
    env = dict(os.environ)
    optimized, version = version.endswith("+"), version.rstrip("+")
    cmd = [exe("smog_" + version)] + [str(a) for a in args] + (OPTIMIZED[version] if optimized else [])
    if version == "omp":
        env["OMP_NUM_THREADS"] = str(workers)
    if version == "mpi":
        cmd = ["mpiexec"] + ([] if WIN else ["--oversubscribe"]) + ["-n", str(workers)] + cmd
    return cmd, env


def run(version, workers, n, M, hours, tag=""):
    """Run one version; return its three output files, or an error text."""
    base = os.path.join(TMP, f"{version}_{workers}_{n}_{M}_{hours}{tag}")
    files = [base + ".txt", base + "_hot.txt", base + "_map.csv"]
    cmd, env = command(version, workers, [n, M, files[0], "--hours", hours,
                                          "--hotspots", files[1], "--probmap", files[2]])
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"HANG: no result after {TIMEOUT} s"
    if p.returncode != 0:
        return None, f"exit code {p.returncode}: {p.stderr.strip()[-200:]}"
    return files, ""


def read(path):
    with open(path) as f:
        return f.read()


def exact_part(path):
    """The columns that do not depend on summation order: member, hour, the 9
    maxima, the 4 counts, and the prob_sum line. (Means and exposure are sums.)"""
    rows = [line.split() for line in read(path).splitlines()]
    return [r if r[0] == "#" else r[:2] + r[11:20] + r[21:] for r in rows]


def judge(files, serial, reference):
    """Apply rules a and b of the docstring. Returns (passed, worst error, note)."""
    p = subprocess.run([sys.executable, os.path.join(ROOT, "kit", "compare.py"),
                        reference, files[0], "1e-9"], capture_output=True, text=True)
    worst = "0"
    for line in p.stdout.splitlines():
        if line.startswith("worst relative error"):
            worst = line.split()[3]
    notes = [] if p.returncode == 0 else ["compare.py FAIL"]
    if exact_part(files[0]) != exact_part(serial[0]):
        notes.append("maxima, counts or prob_sum differ")
    if read(files[1]) != read(serial[1]):
        notes.append("hotspots differ")
    if read(files[2]) != read(serial[2]):
        notes.append("probability map differs")
    return not notes, worst, "; ".join(notes)


def matrix(versions, out=OUT):
    """Groups 1 and 2. Every version against the serial baseline."""
    cases = []
    for name, n, M, hours, ref, counts in TIERS:
        jobs = [(v, w) for v in versions for w in (counts if v.rstrip("+") != "cuda" else [1])]
        cases.append(("tier " + name, n, M, hours, ref, jobs))
    for what, n, M, hours, threads, ranks in EDGES:
        workers = {"omp": threads, "mpi": ranks, "cuda": 1}
        cases.append(("edge: " + what, n, M, hours, None, [(v, workers[v.rstrip("+")]) for v in versions]))

    failed, rows = 0, []
    for name, n, M, hours, ref, jobs in cases:
        serial, err = run("serial", 1, n, M, hours)
        if not serial:
            sys.exit(f"the serial baseline failed on n = {n}: {err}")
        reference = os.path.join(REF, ref) if ref else serial[0]
        for version, workers in [("serial", 1)] * bool(ref) + jobs:
            files, err = (serial, "") if version == "serial" else run(version, workers, n, M, hours)
            ok, worst, note = judge(files, serial, reference) if files else (False, "-", err)
            failed += not ok
            rows.append([name, n, M, hours, version, workers, "yes" if n % workers == 0 else "no",
                         "instructor" if ref else "serial", worst, "PASS" if ok else "FAIL", note])
            print(f"{'PASS' if ok else 'FAIL'}  {name:44s} n={n:<5d} {version:6s} "
                  f"workers={workers:<3d} worst rel. error {worst}  {note}", flush=True)
    with open(os.path.join(out, "test_matrix.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "n", "members", "hours", "version", "workers", "divides_n",
                    "compared_with", "worst_rel_error", "result", "note"])
        w.writerows(rows)
    return len(rows), failed


def errors(versions):
    """Group 3. Each case must end with a message and a non-zero exit code."""
    good = os.path.join(TMP, "x.txt")
    nowhere = os.path.join(TMP, "no_such_folder", "x.txt")
    cases = [("grid too small (n = 2)", v, 2, [2, 1, good]) for v in versions]
    cases += [("33 members", v, 2, [120, 33, good]) for v in versions]
    cases += [("49 hours", v, 2, [120, 1, good, "--hours", 49]) for v in versions]
    cases += [("output folder does not exist", v, 2, [120, 1, nowhere]) for v in versions]
    if "mpi" in versions:
        cases.append(("more ranks than rows (n = 3, 4 ranks)", "mpi", 4, [3, 1, good]))
    if "cuda" in versions:
        cases.append(("grid larger than the GPU memory", "cuda", 1, [60000, 1, good]))
    failed, lines = 0, []
    for what, version, workers, args in cases:
        cmd, env = command(version, workers, args)
        try:
            p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
            text = (p.stderr + p.stdout).strip()
            ok = p.returncode != 0 and text != ""
            said = next((l for l in text.splitlines() if "smog" in l or "cannot" in l), text[:100])
        except subprocess.TimeoutExpired:
            ok, said = False, "HANG"
        failed += not ok
        lines.append(f"{'PASS' if ok else 'FAIL'}  {version:5s} {what:40s} -> {said.strip()}")
        print(lines[-1], flush=True)
    with open(os.path.join(OUT, "error_cases.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return len(cases), failed


def determinism(versions, out=OUT, repeats=10):
    """Group 4. Requirement: maxima, counts, prob_sum, hotspots and the map are
    the same bytes in every run; the sums stay within the tolerance. We also
    record whether the whole statistics file was the same in every run."""
    failed, lines = 0, []
    for version in versions:
        workers = 1 if version.startswith("cuda") else 6
        exact, whole, worst_all, ok = set(), set(), 0.0, True
        serial, _ = run("serial", 1, 120, 4, 48)
        for r in range(repeats):
            files, err = run(version, workers, 120, 4, 48, f"_rep{r}")
            if not files:
                ok = False
                lines.append(f"{version}: {err}")
                break
            good, worst, _ = judge(files, serial, serial[0])
            ok &= good
            worst_all = max(worst_all, float(worst))
            exact.add(str(exact_part(files[0])) + read(files[1]) + read(files[2]))
            whole.add(read(files[0]))
        ok &= len(exact) == 1
        failed += not ok
        lines.append(f"{'PASS' if ok else 'FAIL'}  {version:5s} workers={workers}  {repeats} runs: "
                     f"{len(exact)} version(s) of maxima, counts, hotspots and map; "
                     f"{len(whole)} version(s) of the whole statistics file; "
                     f"worst relative error {worst_all:.2e}")
        print(lines[-1], flush=True)
    with open(os.path.join(out, "determinism.txt"), "w") as f:
        f.write("tier S, 4 members, 48 hours\n" + "\n".join(lines) + "\n")
    return len(versions), failed


def gputools(versions, out=OUT):
    """Group 5. Each tool runs smog_cuda and must report zero problems."""
    version = next((v for v in versions if v.startswith("cuda")), None)
    if version is None:
        return 0, 0
    M = 2 if version == "cuda+" else 1           # the kept fields need a second member
    path = os.environ.get("CUDA_PATH", "/usr/local/cuda")
    tool = os.path.join(path, "compute-sanitizer", "compute-sanitizer" + (".exe" if WIN else ""))
    if not os.path.exists(tool):
        sys.exit(f"{tool} was not found. It is part of the CUDA Toolkit; CUDA_PATH must name its folder.")
    checks = [("memcheck", ["--leak-check", "full"], "ERROR SUMMARY: 0 errors"),
              ("racecheck", [], "RACECHECK SUMMARY: 0 hazards")]
    failed, lines = 0, []
    for name, options, clean in checks:
        cmd, env = command(version, 1, [121, M, os.path.join(TMP, "tool.txt"), "--hours", 2,
                                         "--hotspots", os.path.join(TMP, "tool_hot.txt")])
        p = subprocess.run([tool, "--tool", name] + options + cmd, env=env,
                           capture_output=True, text=True, timeout=TIMEOUT)
        text = p.stdout + p.stderr
        ok = p.returncode == 0 and clean in text
        failed += not ok
        summary = [l.strip("= ") for l in text.splitlines() if "SUMMARY" in l]
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name:10s} n=121, {M} member{'s' if M > 1 else ''}, 2 hours: {'; '.join(summary)}")
        print(lines[-1], flush=True)
    with open(os.path.join(out, "gpu_tools.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return len(checks), failed


def optimized(versions):
    """Phase 3: the same matrix, determinism test and GPU checks with the switches on."""
    out = os.path.join(ROOT, "results", "phase3")
    os.makedirs(out, exist_ok=True)
    versions = [v + "+" for v in versions]
    done = [group(versions, out) for group in (matrix, determinism, gputools)]
    count, failed = sum(c for c, _ in done), sum(f for _, f in done)
    with open(os.path.join(out, "test_summary.txt"), "w") as f:
        f.write(f"{count - failed} of {count} tests passed with the "
                f"optimisations on; versions tested: {', '.join(versions)}\n")
    return count, failed


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    if not os.path.exists(exe("smog_serial")):
        sys.exit("the programs are not built yet; the README says how")
    versions = testable()
    groups = {"matrix": matrix, "errors": errors, "determinism": determinism, "gputools": gputools,
              "optimized": optimized}
    phase2 = [name for name in groups if name != "optimized"]
    chosen = sys.argv[1:] or phase2
    if any(name not in groups for name in chosen):
        sys.exit(__doc__)
    total = bad = 0
    for name in chosen:
        group = groups[name]
        print(f"\n--- {name} ---")
        count, failed = group(versions)
        total, bad = total + count, bad + failed
    line = f"{total - bad} of {total} tests passed; versions tested: {', '.join(versions)}"
    if chosen == phase2:                                # only a full run is recorded
        with open(os.path.join(OUT, "summary.txt"), "w") as f:
            f.write(line + "\n")
    print("\n" + line)
    sys.exit(1 if bad or len(versions) < 3 else 0)      # an incomplete run is not a passed run


if __name__ == "__main__":
    main()
