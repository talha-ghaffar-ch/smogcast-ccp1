#!/usr/bin/env python3
"""checks.py -- run groups of tests/run_tests.py, but write the results into another folder.

Usage:  python app/checks.py FOLDER phase2|optimized GROUP ...
        GROUP is matrix, errors, determinism or gputools; "optimized" switches the
        Phase 3 optimisations on.
The tests are those of run_tests.py, unchanged. Started from the app, they must not
overwrite the results in results/phase2 and results/phase3 that our reports use.
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import run_tests                       # noqa: E402

folder, mode, groups = sys.argv[1], sys.argv[2], sys.argv[3:]
run_tests.OUT = folder                              # where the result files go
run_tests.TMP = os.path.join(folder, "forecasts")   # where the test runs write
os.makedirs(run_tests.TMP, exist_ok=True)

built = [v for v in ("omp", "mpi", "cuda") if os.path.exists(run_tests.exe("smog_" + v))]
versions = [v + "+" for v in built] if mode == "optimized" else built
for group in groups:
    print(f"--- {group} ---", flush=True)
    if group == "errors":
        run_tests.errors(built)                     # wrong input: the switches do not matter
    else:
        getattr(run_tests, group)(versions, folder)
shutil.rmtree(run_tests.TMP)                        # large, and no longer needed
