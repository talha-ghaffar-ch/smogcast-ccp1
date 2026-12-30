#!/usr/bin/env python3
"""server.py -- the SmogCast app: a page in the browser and this small server behind it.

Usage:  python app/server.py [--port 8765] [--no-browser]        (Linux: python3)

The page (app/static) sends requests, this file answers them, jobs.py runs the programs,
results.py reads their output files and report.py writes the Word report. Only the Python
standard library is needed; the Word report also needs python-docx and matplotlib.

Safety: the server listens on 127.0.0.1 only, so no other computer can reach it. Every value
from the page is checked against a list or a range before it is used, and programs are
started without a shell.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import signal
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import jobs
import results
from jobs import RUNS, VERSIONS, WIN, Job, count

STATIC = os.path.join(jobs.APP, "static")
PAGES = {"/": "index.html", "/app.js": "app.js", "/charts.js": "charts.js", "/style.css": "style.css"}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".csv": "text/csv", ".txt": "text/plain",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
DOWNLOADS = ["report.docx", "stats.txt", "hotspots.txt", "map.csv", "timings.csv", "timings_raw.csv",
             "test_matrix.csv", "log.txt"]
TIERS = {"S": 120, "M": 480, "L": 1200, "XL": 2400}
CORES = os.cpu_count() or 1
REPORT_READY = all(importlib.util.find_spec(p) for p in ("docx", "matplotlib"))

versions = {}                          # what detect() found
job = None                             # the running job, or the last one
job_lock, report_lock = threading.Lock(), threading.Lock()


class BadInput(Exception):
    """The request cannot be done; the text is shown to the user."""


# ---- check the values that come from the page -------------------------------------------
def whole(data, name, low, high):
    value = data.get(name)
    if type(value) is not int or not low <= value <= high:
        raise BadInput(f"{name} must be a whole number from {low} to {high}")
    return value


def choice(data, name, allowed):
    value = data.get(name)
    if not isinstance(value, str) or value not in allowed:
        raise BadInput(f"{name} must be one of: {', '.join(allowed)}")
    return value


def setting(version, workers, optimized, n, members):
    """One version with its settings. The serial program has no optimisation switch."""
    if not versions[version]["ok"]:
        raise BadInput(f"{VERSIONS[version]} cannot run on this computer: {versions[version]['note']}")
    return {"version": version, "workers": workers if version in ("omp", "mpi") else 1,
            "optimized": optimized and version != "serial", "n": n, "members": members}


def saved(run_id):
    """The run with this id. Only ids of saved runs are accepted, so no other path can be asked for."""
    for run in jobs.saved_runs():
        if run["id"] == run_id:
            return run
    raise BadInput("this run does not exist any more")


# ---- start a job ---------------------------------------------------------------------------
def start(kind, title, total, work):
    global job
    with job_lock:
        if job and job.state == "running":
            raise BadInput("another job is running; wait for it or stop it first")
        job = Job(kind, title, total, work)
    return job.status()


def start_forecast(data):
    tier = choice(data, "tier", TIERS)
    s = setting(choice(data, "version", VERSIONS), whole(data, "workers", 1, CORES), data.get("optimized") is True,
                TIERS[tier], whole(data, "members", 1, 32))
    s.update(tier=tier, hours=whole(data, "hours", 1, 48))
    return start("forecast", f"Forecast, grid {tier}, {count(s['members'], 'member')}, {count(s['hours'], 'hour')}, {VERSIONS[s['version']]}",
                 s["members"] * s["hours"], lambda j: jobs.forecast(j, s))


def start_timing(data):
    """versions: every version on the same grid, serial first. strong: one version, more and more
    workers. weak: the grid grows with the workers, so each one keeps the same number of cells."""
    study = choice(data, "study", ["versions", "strong", "weak"])
    tier, members = choice(data, "tier", TIERS), whole(data, "members", 1, 32)
    n, workers = TIERS[tier], whole(data, "workers", 1, CORES)
    s = {"study": study, "tier": tier, "members": members, "hours": whole(data, "hours", 1, 48),
         "reps": whole(data, "reps", 1, 10)}
    if study == "versions":
        s["rows"] = [setting(v, workers, optimized, n, members) for v in VERSIONS if v == "serial" or versions[v]["ok"]
                     for optimized in ([False] if v == "serial" else [False, True])]
    else:
        version = choice(data, "version", ["omp", "mpi"])
        counts = [p for p in (1, 2, 4, 6, 8, 12, 16) if p < workers] + [workers]
        s["rows"] = [setting(version, p, data.get("optimized") is True,
                             round(n * p ** 0.5) if study == "weak" else n, members) for p in counts]
    name = {"versions": "all versions", "strong": "strong scaling", "weak": "weak scaling"}[study]
    return start("timing", f"Timing, {name}, grid {tier}, {count(members, 'member')}, {count(s['hours'], 'hour')}",
                 len(s["rows"]) * (s["reps"] + 1), lambda j: jobs.timing(j, s))


def start_tests(data):
    if not versions["serial"]["ok"]:
        raise BadInput("the tests compare with the serial version, which cannot run here")
    asked = data.get("groups")
    groups = [g for g in ("matrix", "errors", "determinism", "gputools") if isinstance(asked, list) and g in asked]
    if not groups:
        raise BadInput("choose at least one group of tests")
    s = {"groups": groups, "optimized": data.get("optimized") is True}
    return start("tests", "Tests: " + ", ".join(groups), None, lambda j: jobs.tests(j, s))


def start_build(_):
    if not jobs.make_program():
        raise BadInput("make was not found; the README lists the tools to install")
    return start("build", "Build the programs", None, lambda j: jobs.build(j, find_versions))


def find_versions():
    versions.update(jobs.detect())
    return versions


def delete(data):
    global job
    run_id = saved(data.get("id"))["id"]
    shutil.rmtree(os.path.join(RUNS, run_id))
    if job and job.saved == run_id:
        job = None                                     # the page must not link to it any more
    return {}


def stop(_):
    if job:
        job.stop()
    return {}


def quit_app(_):
    stop(_)
    threading.Timer(0.5, server.shutdown).start()      # answer this request first
    return {}


POST = {"/api/forecast": start_forecast, "/api/timing": start_timing, "/api/tests": start_tests,
        "/api/build": start_build, "/api/stop": stop, "/api/delete": delete, "/api/quit": quit_app}


# ---- answer a question -----------------------------------------------------------------------
def state(_):
    return {"versions": versions, "machine": jobs.MACHINE["name"], "cores": CORES, "report": REPORT_READY,
            "job": job.status() if job else None}


def run_details(query):
    run = saved(query.get("id"))
    return dict(run, results=results.forecast_results(run)) if run["kind"] == "forecast" else run


def hotspots(query):
    return results.top20(saved(query.get("id")), int(query.get("m", 0)), int(query.get("h", 1)))


def compare(query):
    """Do two forecasts lead to the same decisions? (scripts/tier_agreement.py)"""
    a, b = saved(query.get("a")), saved(query.get("b"))
    if a["kind"] != "forecast" or b["kind"] != "forecast":
        raise BadInput("choose two forecasts")
    files = [os.path.join(RUNS, r["id"], jobs.STATS) for r in (a, b)]
    p = jobs.subprocess.run([sys.executable, os.path.join(jobs.ROOT, "scripts", "tier_agreement.py")] + files
                            + ["first vs second"], capture_output=True, text=True)
    days = [results.districts(results.load(f), r["members"], r["hours"]) for f, r in zip(files, (a, b))]
    return {"a": a, "b": b, "text": p.stdout, "days": days}


GET = {"/api/state": state, "/api/runs": lambda _: jobs.saved_runs(), "/api/run": run_details,
       "/api/hotspots": hotspots, "/api/compare": compare}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, kind="application/json", extra=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + ("" if "openxml" in kind else "; charset=utf-8"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def answer(self, function, argument):
        """Call the function; a mistake becomes a message, never a crash of the server."""
        try:
            code, body = 200, function(argument)
        except (BadInput, ValueError) as e:
            code, body = 400, {"error": str(e)}
        except Exception as e:
            code, body = 500, {"error": f"{type(e).__name__}: {e}"}
        self.reply(code, body)

    def from_our_page(self):
        """Refuse requests that another website sends to this address through the browser."""
        own = [f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"]
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in own and (origin is None or origin in ["http://" + o for o in own]):
            return True
        self.reply(403, {"error": "only the SmogCast page may use this address"})
        return False

    def do_GET(self):
        if not self.from_our_page():
            return
        url = urlparse(self.path)
        query = {name: values[0] for name, values in parse_qs(url.query).items()}
        if url.path in PAGES:
            with open(os.path.join(STATIC, PAGES[url.path]), "rb") as f:
                self.reply(200, f.read(), TYPES[os.path.splitext(PAGES[url.path])[1]])
        elif url.path in GET:
            self.answer(GET[url.path], query)
        elif url.path == "/file":
            self.download(query)
        else:
            self.reply(404, {"error": "no such page"})

    def do_POST(self):
        if not self.from_our_page():
            return
        try:
            data = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 10000)) or b"{}")
        except ValueError:
            data = None
        if self.path not in POST or not isinstance(data, dict):
            self.reply(400, {"error": "this request is not understood"})
        else:
            self.answer(POST[self.path], data)

    def download(self, query):
        try:
            run, name = saved(query.get("id")), choice(query, "name", DOWNLOADS)
            path = os.path.join(RUNS, run["id"], name)
            if name == "report.docx":
                if not REPORT_READY:
                    raise BadInput("the Word report needs python-docx and matplotlib, see the README")
                import report                          # here, because matplotlib loads slowly
                with report_lock:
                    report.write(run, path)
            if not os.path.exists(path):
                raise BadInput(f"this run has no file {name}")
        except BadInput as e:
            return self.reply(400, str(e).encode(), "text/plain")
        except Exception as e:
            return self.reply(500, f"The report could not be written: {type(e).__name__}: {e}".encode(), "text/plain")
        with open(path, "rb") as f:
            self.reply(200, f.read(), TYPES[os.path.splitext(name)[1]],
                       [("Content-Disposition", f'attachment; filename="smogcast-{run["id"]}-{name}"')])

    def log_message(self, *args):
        pass                                           # do not print every request


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not WIN                      # on Windows it would allow two servers on one port

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):     # the browser left: not our error
            super().handle_error(request, client_address)


def main():
    global server
    p = argparse.ArgumentParser(description="SmogCast app")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    address = f"http://127.0.0.1:{a.port}"
    try:
        server = Server(("127.0.0.1", a.port), Handler)
    except OSError:
        print(f"Port {a.port} is in use. If SmogCast is already running, open {address} in the browser;\n"
              f"if not, choose another port, for example: --port {a.port + 1}")
        sys.exit(1)
    if WIN:                                            # a missing DLL: an error code, not a pop-up window
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)
    os.makedirs(RUNS, exist_ok=True)
    for name in os.listdir(RUNS):                      # left over if the app was closed during a run;
        path = os.path.join(RUNS, name)                # a day old, so it is not the job of another server
        if re.fullmatch(r"\d{8}-\d{6}-\d{3}", name) and not os.path.exists(os.path.join(path, "run.json")) \
                and time.time() - os.path.getmtime(path) > 86400:
            shutil.rmtree(path, ignore_errors=True)
    print("SmogCast: testing which versions run on this computer ...", flush=True)
    for v in find_versions().values():
        print(f"  {v['name']:7s} {'ready' if v['ok'] else 'not available'}  {v['note']}")
    threading.Thread(target=jobs.read_machine, daemon=True).start()
    print(f"SmogCast is running at {address}\nTo close it, press Ctrl+C here or Quit on the page.", flush=True)
    if not a.no_browser:
        webbrowser.open(address)

    def leave(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, leave)
    if not WIN:
        signal.signal(signal.SIGHUP, leave)            # the terminal window was closed
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    stop(None)                                         # do not leave a forecast running
    print("SmogCast is closed.")


if __name__ == "__main__":
    main()
