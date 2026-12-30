#!/usr/bin/env python3
"""test_app.py -- test the app without a browser, on Windows or Linux.

Usage:  python app/test_app.py         (Linux: python3; build the programs first)

It starts the server on a free port and sends the same requests as the page:
  1. a forecast with every version that runs here, checked with compare.py against the
     instructor's reference, and the files and the Word report of each
  2. wrong input, which must give a message        3. stopping a run
  4. a small timing study                          5. requests from another website
The runs it makes are deleted at the end. It takes about half a minute.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

APP = os.path.dirname(os.path.abspath(__file__))
failed = 0


def say(ok, text):
    global failed
    failed += not ok
    print("PASS " if ok else "FAIL ", text, flush=True)


def ask(path, data=None, **headers):
    """Returns the status code and the answer. With data it is a POST request."""
    body = None if data is None else json.dumps(data).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(address + path, body, headers), timeout=60) as answer:
            code, raw = answer.status, answer.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    return code, raw if path.startswith("/file") else json.loads(raw)


def finish(limit=300):
    """Wait until the job has ended and return its last status."""
    for _ in range(limit * 5):
        job = ask("/api/state")[1]["job"]
        if job["state"] != "running":
            return job
        time.sleep(0.2)
    return {"state": "hang", "saved": None, "message": f"no end after {limit} s"}


def main():
    small = {"tier": "S", "version": "serial", "workers": 1, "optimized": False, "members": 32, "hours": 48}
    state, made = ask("/api/state")[1], []
    ready = [v for v, found in state["versions"].items() if found["ok"]]
    print("versions that run here:", ", ".join(ready), "\n")
    say("serial" in ready, "the serial version runs")

    for version in ready:
        for optimized in ([False] if version == "serial" else [False, True]):
            workers = min(4, state["cores"]) if version in ("omp", "mpi") else 1
            ask("/api/forecast", dict(small, version=version, workers=workers, optimized=optimized))
            job, name = finish(), version + (" with its optimisation" if optimized else "")
            if job["state"] != "done":
                say(False, f"{name}: {job['message']}")
                continue
            made.append(job["saved"])
            r = ask("/api/run?id=" + job["saved"])[1]["results"]["requirements"]
            say(r[3]["state"] == "yes" and r[4]["state"] == "yes", f"{name}: {r[3]['why']}")
    files = ["stats.txt", "hotspots.txt", "map.csv", "log.txt"] + ["report.docx"] * state["report"]
    for name in files:
        code, raw = ask(f"/file?id={made[0]}&name={name}")
        say(code == 200 and len(raw) > 100, f"download {name}, {len(raw)} bytes")
    if not state["report"]:
        print("NOT TESTED: the Word report, because python-docx or matplotlib is not installed")

    for what, change in [("unknown grid", {"tier": "Q"}), ("33 members", {"members": 33}), ("0 hours", {"hours": 0}),
                         ("text instead of a number", {"members": "4; echo"}), ("half a member", {"members": 1.5}),
                         ("unknown version", {"version": "../x"}), ("too many workers", {"workers": 10 ** 6})]:
        code, answer = ask("/api/forecast", dict(small, **change))
        say(code == 400 and "error" in answer, f"wrong input, {what}: {answer.get('error')}")
    say(ask("/file?id=../..&name=log.txt")[0] == 400, "a file outside the saved runs is refused")
    say(ask("/api/state", Origin="http://other.example")[0] == 403, "a request from another website is refused")

    fast = "mpi" if "mpi" in ready else "serial"       # a long run that we stop
    ask("/api/forecast", dict(small, tier="L", version=fast, workers=min(4, state["cores"])))
    time.sleep(1.5)
    code, answer = ask("/api/forecast", small)
    say(code == 400, f"a second job at the same time: {answer.get('error')}")
    ask("/api/stop", {})
    job = finish(20)
    say(job["state"] == "stopped", f"stop a running forecast ({fast}): {job['state']} after {job.get('seconds', 0):.1f} s")

    ask("/api/timing", {"study": "versions", "tier": "S", "members": 2, "hours": 48, "reps": 2, "workers": 2})
    job = finish()
    say(job["state"] == "done", f"timing study: {job['done']} of {job['total']} runs")
    if job["saved"]:
        made.append(job["saved"])
        rows = ask("/api/run?id=" + job["saved"])[1]["rows"]
        say(all(r["check"]["result"] == "PASS" for r in rows), f"all {len(rows)} rows of the study match the reference")
    for run in made:
        ask("/api/delete", {"id": run})
    left = [r["id"] for r in ask("/api/runs")[1] if r["id"] in made]
    say(not left, "the test runs are deleted")


if __name__ == "__main__":
    with socket.socket() as s:                         # let the system choose a free port
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    address = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([sys.executable, os.path.join(APP, "server.py"), "--port", str(port), "--no-browser"])
    try:
        for _ in range(100):
            try:
                ask("/api/state")
                break
            except OSError:
                time.sleep(0.3)
        main()
    finally:
        try:
            ask("/api/quit", {})
            server.wait(15)
        except (OSError, subprocess.TimeoutExpired):
            server.kill()
    print("\nALL APP TESTS PASSED" if not failed else f"\n{failed} APP TESTS FAILED")
    sys.exit(1 if failed else 0)
