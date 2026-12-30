"""jobs.py -- the work behind the SmogCast app: which versions run on this computer,
and the four kinds of jobs (forecast, timing study, tests, build).

The app does no smog calculation. It starts the programs of this repository in the
same way as tests/run_tests.py does and reads the files they write. Every job gets its
own folder app/runs/<id>/, so nothing in results/ is changed. Only one job runs at a
time, because two at once would disturb each other's timings.
"""
import csv
import json
import math
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)
RUNS = os.path.join(APP, "runs")
sys.path += [os.path.join(ROOT, "tests"), os.path.join(ROOT, "scripts")]
import run_tests                                       # noqa: E402
from run_tests import WIN, command, exe                # noqa: E402  how to start a version

VERSIONS = {"serial": "Serial", "omp": "OpenMP", "mpi": "MPI", "cuda": "CUDA"}
STATS, HOTSPOTS, MAP = "stats.txt", "hotspots.txt", "map.csv"      # the three output files
PARTS = ["init", "host", "copy", "stencil", "halo", "reduce", "output"]
# the instructor's reference files, by grid size: {120: "ref_S_n120_M32.txt", 480: ...}
REFERENCE = {n: ref for _, n, _, _, ref, _ in run_tests.TIERS if ref}


def count(number, word):
    """1 member, 2 members"""
    return f"{number} {word}" + ("" if number == 1 else "es" if word.endswith("ss") else "s")


# ---- 1. what can this computer run? -----------------------------------------------
def detect():
    """Test every version with the smallest possible forecast (3 x 3 cells, 1 hour).
    This finds every problem in one way: not built, no mpiexec, no NVIDIA GPU, ..."""
    os.makedirs(RUNS, exist_ok=True)
    found = {}
    for v in VERSIONS:
        ok, note = False, "not built yet"
        if os.path.exists(exe("smog_" + v)):
            cmd, env = command(v, 1, [3, 1, os.path.join(RUNS, "detect.txt"), "--hours", 1])
            try:
                p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
                ok, text = p.returncode == 0, (p.stdout + p.stderr).strip()
                gpu = re.search(r"GPU: (.+)", text)
                last = (text.splitlines() or [f"stops with exit code {p.returncode}"])[-1]
                note = "" if ok else last.split(" failed: ")[-1]          # the reason only
                if ok and gpu:
                    note = gpu[1]
                if p.returncode == 0xC0000135:         # Windows: a DLL was not found
                    note = r"a file of GCC is missing; C:\msys64\ucrt64\bin must be on the PATH"
            except FileNotFoundError:
                note = "mpiexec is not installed or not on the PATH"
            except (OSError, subprocess.TimeoutExpired) as e:
                note = f"does not start: {e}"
        found[v] = {"name": VERSIONS[v], "ok": ok, "note": note}
    return found


MACHINE = {"name": "reading ..."}                      # filled in by read_machine()
machine_known = threading.Event()


def read_machine():
    """The computer's description, written by scripts/platform_info.py (about 10 s)."""
    path = os.path.join(RUNS, "machine.txt")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "platform_info.py"), path], capture_output=True)
    text = open(path).read() if os.path.exists(path) else ""
    parts = [re.search(rf"^{name} +(.+)", text, re.M) for name in ("cpu", "gpu", "os")]
    MACHINE["name"] = "; ".join(p[1].split(",")[0].strip() for p in parts if p) or sys.platform
    machine_known.set()


# ---- 2. one job in the background ----------------------------------------------------
class Stopped(Exception):
    """The user pressed Stop."""


class Job:
    """work(job) does the job in its own thread and returns what goes into run.json,
    or None if there is nothing to keep. The page asks for status() every second."""

    def __init__(self, kind, title, total, work):
        now = time.time()
        self.id = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}"
        self.kind, self.title, self.total = kind, title, total
        self.state, self.message, self.saved = "running", "", None
        self.done = lambda: 0                          # replaced by the job: steps finished
        self.start, self.end = now, None
        self.process, self.stop_asked, self.lock = None, False, threading.Lock()
        self.folder = os.path.join(RUNS, self.id)
        self.log = os.path.join(self.folder, "log.txt")
        self.last_log = ""
        os.makedirs(self.folder)
        threading.Thread(target=self._thread, args=(work,), daemon=True).start()

    def path(self, name):
        return os.path.join(self.folder, name)

    def _thread(self, work):
        state = "done"
        machine_known.wait(60)                         # reading it would disturb the first timing
        try:
            run = work(self)
            if run:
                run.update(id=self.id, kind=self.kind, title=self.title, machine=MACHINE["name"],
                           date=time.strftime("%d %B %Y, %H:%M", time.localtime(self.start)))
                with open(self.path("run.json"), "w") as f:
                    json.dump(run, f, indent=1)
                self.saved = self.id
        except Stopped:
            state, self.message = "stopped", "Stopped. Nothing was saved."
        except Exception as e:                         # shown on the page, never a crash
            state, self.message = "failed", str(e) or type(e).__name__
        self.last_log = self.log_tail()
        if not self.saved:
            shutil.rmtree(self.folder, ignore_errors=True)
        self.end, self.state = time.time(), state      # last, so the page sees a finished job

    def run(self, cmd, env=None):
        """Start one program and wait for it. Its messages go to log.txt.
        Returns the exit code and the wall-clock time."""
        with self.lock:                                # stop() cannot come in between
            if self.stop_asked:
                raise Stopped
            with open(self.log, "a") as log:
                log.write("> " + " ".join(cmd) + "\n")
                log.flush()
                t0 = time.perf_counter()
                # a list of arguments and no shell: nothing in it can be read as a command
                try:
                    self.process = subprocess.Popen(cmd, env=env, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                                    stderr=subprocess.STDOUT, start_new_session=not WIN)
                except FileNotFoundError:
                    raise RuntimeError(f"{os.path.basename(cmd[0])} was not found. Restart SmogCast and build the programs.")
        code = self.process.wait()
        seconds = time.perf_counter() - t0
        if self.stop_asked:
            raise Stopped
        return code, seconds

    def stop(self):
        """End the running program together with everything it started (MPI ranks, gcc)."""
        with self.lock:
            self.stop_asked = True
            if self.process is None or self.process.poll() is not None:
                return
            if WIN:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)], capture_output=True)
                return
            os.killpg(self.process.pid, signal.SIGTERM)          # mpiexec passes it on
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)

    def log_tail(self, lines=40):
        try:
            with open(self.log, errors="replace") as f:
                return "\n".join(f.read().splitlines()[-lines:])
        except OSError:
            return self.last_log

    def status(self):
        return {"id": self.id, "kind": self.kind, "title": self.title, "state": self.state,
                "message": self.message, "saved": self.saved, "done": self.done(), "total": self.total,
                "seconds": (self.end or time.time()) - self.start, "log": self.log_tail()}


def run_version(job, s, files, hours):
    """Run one version once with the settings s; return its own TIMING line as numbers."""
    args = [s["n"], s["members"], job.path(files[0]), "--hours", hours]
    if len(files) == 3:
        args += ["--hotspots", job.path(files[1]), "--probmap", job.path(files[2])]
    cmd, env = command(s["version"] + ("+" if s["optimized"] else ""), s["workers"], args)
    code, wall = job.run(cmd, env)
    lines = job.log_tail().splitlines()
    timing = [line for line in lines if line.startswith("TIMING")]
    if code != 0 or not timing:
        raise RuntimeError(f"{VERSIONS[s['version']]} stopped with exit code {code}: {lines[-1]}")
    values = dict(re.findall(r"(\w+)=([\d.eE+-]+)", timing[-1]))
    times = {part: float(values.get(part, 0)) for part in ["total"] + PARTS}
    return dict(times, wall=wall), " ".join(cmd).replace(ROOT + os.sep, "").replace(job.folder + os.sep, "")


# ---- 3. correctness: the instructor's compare.py ---------------------------------------
def rows_of(path):
    """The lines of a statistics file by (member, hour)."""
    with open(path) as f:
        return {tuple(line.split()[:2]): line for line in f if line.strip() and line[0] != "#"}


def check(stats, n, other=None):
    """Compare a statistics file with a reference on the same grid. A line depends only on
    the grid, the member and the hour, so a shorter run is checked on the lines that both
    files have. Reference: the instructor's file, else "other" (path, name), else a saved
    serial run."""
    candidates = [(os.path.join(run_tests.REF, REFERENCE[n]), "the instructor's reference")] if n in REFERENCE else []
    candidates += [other] if other else []
    candidates += [(os.path.join(RUNS, r["id"], STATS), f"the serial run of {r['date']}") for r in saved_runs()
                   if r["kind"] == "forecast" and r["version"] == "serial" and r["n"] == n]
    mine = rows_of(stats)
    for path, name in candidates:
        ref = rows_of(path) if os.path.exists(path) and path != stats else {}
        common = [key for key in mine if key in ref]
        if not common:
            continue
        a, b, small = path, stats, []
        if len(common) < max(len(mine), len(ref)):     # keep only the common lines
            small = [stats + ".ref", stats + ".mine"]
            a, b = small
            for file, rows, end in ((a, ref, ""), (b, mine, "# prob_sum 0\n")):
                with open(file, "w") as f:
                    f.write("".join(rows[key] for key in common) + end)
        p = subprocess.run([sys.executable, os.path.join(ROOT, "kit", "compare.py"), a, b, "1e-9"],
                           capture_output=True, text=True)
        for file in small:
            os.remove(file)
        worst = re.search(r"worst relative error (\S+)", p.stdout)
        return {"result": "PASS" if p.returncode == 0 else "FAIL", "against": name,
                "worst": worst[1] if worst else "0", "rows": len(common), "of": len(mine)}
    return {"result": "none"}


def saved_runs():
    """run.json of every finished job, the newest first."""
    runs = []
    for name in sorted(os.listdir(RUNS), reverse=True):
        path = os.path.join(RUNS, name, "run.json")
        if os.path.exists(path):
            with open(path) as f:
                runs.append(json.load(f))
    return runs


# ---- 4. the four kinds of jobs -----------------------------------------------------------
def forecast(job, s):
    """One forecast with all output files (R5)."""
    def hours_done():                                  # 20 hotspot lines per member and hour
        try:
            with open(job.path(HOTSPOTS)) as f:
                return sum(1 for _ in f) // 20
        except OSError:
            return 0
    job.done = hours_done
    times, cmd = run_version(job, s, [STATS, HOTSPOTS, MAP], s["hours"])
    return dict(s, times=times, command=cmd)


def steps_per_hour(n):
    """The same rule as make_grid() in kit/smog_common.h."""
    dx = 120000 / n
    return math.ceil(3600 / (0.9 / (6 / dx + 200 / dx ** 2)) - 1e-9)


def timing(job, s):
    """Method of Phases 2 and 3: one warm-up run that is not counted, then s["reps"] timed
    runs; the settings take turns, so a slow moment of the PC cannot favour one of them."""
    rows, finished = s["rows"], []
    job.done = lambda: len(finished)
    raw = [[] for _ in rows]
    for rep in range(s["reps"] + 1):
        for i, row in enumerate(rows):
            times, _ = run_version(job, row, [f"stats{i}.txt"], s["hours"])
            finished.append(i)
            if rep > 0:                                # round 0 is the warm-up
                raw[i].append(times)
    weak = s["study"] == "weak"

    def cost(row):
        """What the speedup compares. In weak scaling the grids differ, so it is the time of one
        step (stencil and halo messages), as in the final report."""
        return (row["stencil"] + row["halo"]) / steps_per_hour(row["n"]) if weak else row["total"]
    for i, row in enumerate(rows):
        totals = [t["total"] for t in raw[i]]
        row.update(raw[i][totals.index(min(totals))], total=min(totals), median=statistics.median(totals))
        ratio = cost(rows[0]) / cost(row)              # row 0 is the baseline
        row["speedup"] = ratio * row["workers"] if weak else ratio
        row["efficiency"] = None if row["version"] == "cuda" else row["speedup"] / row["workers"]
        same_grid = i > 0 and row["n"] == rows[0]["n"]
        row["check"] = check(job.path(f"stats{i}.txt"), row["n"],
                             (job.path("stats0.txt"), "the first row of this table") if same_grid else None)
    head = ["version", "workers", "optimized", "n", "members"]
    with open(job.path("timings.csv"), "w", newline="") as f:
        names = head + ["total", "median", "speedup", "efficiency"] + PARTS
        csv.writer(f).writerows([names] + [[row[name] for name in names] for row in rows])
    with open(job.path("timings_raw.csv"), "w", newline="") as f:
        csv.writer(f).writerows([head + ["rep", "total"] + PARTS] + [
            [row[name] for name in head] + [r + 1, t["total"]] + [t[p] for p in PARTS]
            for row, runs in zip(rows, raw) for r, t in enumerate(runs)])
    return dict(s, rows=rows)


def tests(job, s):
    """The test suite of the repository (tests/run_tests.py), writing into this job's folder."""
    def results():
        return [line for line in job.log_tail(10 ** 6).splitlines() if line[:4] in ("PASS", "FAIL")]
    job.done = lambda: len(results())
    code, _ = job.run([sys.executable, "-u", os.path.join(APP, "checks.py"), job.folder,
                       "optimized" if s["optimized"] else "phase2"] + s["groups"])
    lines = results()
    if code != 0 or not lines:
        raise RuntimeError("the test program stopped early:\n" + job.log_tail(5))
    return dict(s, lines=lines, passed=sum(line.startswith("PASS") for line in lines))


def make_program():
    return shutil.which("mingw32-make") or shutil.which("make")


def build(job, on_built):
    """Build what is missing with the Makefile. -k: if one version cannot be built (for
    example no CUDA), still build the others."""
    cmd = [make_program(), "-k"] + (["SHELL=cmd.exe"] if WIN else [])
    code, _ = job.run(cmd + [os.path.basename(exe("smog_" + v)) for v in VERSIONS])
    versions = on_built()                              # test again what runs here
    missing = [f"{v['name']}: {v['note']}" for v in versions.values() if not v["ok"]]
    job.message = "Not available: " + "; ".join(missing) if missing else "All four versions are ready."
