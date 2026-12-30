"""results.py -- turn the output files of one forecast into what the page and the report show.

The decision rule and the file reader come from scripts/advisory.py, so the app gives the
same advice as our Phase 3 documents:
    CLOSE  if at least half of the members have the district mean above 250 ug/m3
    WARN   if at least half of the members have it above 150 ug/m3
"""
import os
import statistics
from collections import defaultdict

from jobs import HOTSPOTS, MAP, RUNS, STATS, check, count
from advisory import NAMES, advice, load, members_above     # scripts/advisory.py

CUTOFFS = [0.3, 0.5, 0.7]              # 0.5 is our rule; the others show how sensitive it is


def low_mid_high(values):
    return [min(values), statistics.median(values), max(values)]


def districts(rows, members, hours):
    """Members above the limits and the advice, per district, for hours 1-24 and 25-48."""
    days = []
    for first, last in ((1, min(24, hours)), (25, hours)):
        if last < first:
            continue
        day, table = range(first, last + 1), []
        for d, name in enumerate(NAMES):
            table.append({
                "name": name,
                "above150": members_above(rows, d, day, 150, members),
                "above250": members_above(rows, d, day, 250, members),
                "peak": low_mid_high([max(rows[m, h][d] for h in day) for m in range(members)]),
                "advice": [advice(rows, d, day, members, cutoff) for cutoff in CUTOFFS]})
        days.append({"title": f"Hours {first} to {last}", "districts": table})
    return days


def hourly(rows, members, hours, n):
    """For every hour the lowest, middle and highest member: 9 district means, the
    population-weighted exposure (column 18) and the area above 150 and 250 (19, 20)."""
    def series(column, scale=1.0):
        return [low_mid_high([rows[m, h][column] * scale for m in range(members)]) for h in range(1, hours + 1)]
    return {"means": [series(d) for d in range(9)], "exposure": series(18),
            "area150": series(19, 100 / n ** 2), "area250": series(20, 100 / n ** 2)}


def read_hotspots(folder):
    """Yields member, hour, rank, x_km, y_km, concentration for every line."""
    with open(os.path.join(folder, HOTSPOTS)) as f:
        for line in f:
            if line[0] != "#":
                m, h, rank, _, _, x, y, c = line.split()
                yield int(m), int(h), int(rank), float(x), float(y), float(c)


def hotspot_places(folder, pairs):
    """The ten 1 km squares that are in the top-20 list most often. pairs = members x hours."""
    seen, worst = defaultdict(set), defaultdict(float)
    for m, h, _, x, y, c in read_hotspots(folder):
        square = int(x), int(y)
        seen[square].add((m, h))
        worst[square] = max(worst[square], c)
    often = sorted(seen, key=lambda s: (-len(seen[s]), -worst[s]))[:10]
    return [{"x": x + 0.5, "y": y + 0.5, "percent": 100 * len(seen[x, y]) / pairs, "highest": worst[x, y],
             "district": NAMES[y // 40 * 3 + x // 40]} for x, y in often]


def duration(seconds):
    return f"{seconds:.1f} seconds" if seconds < 60 else f"{seconds / 60:.1f} minutes"


def requirements(run, checked, files_ok):
    """The brief's requirements R1 to R6 for this run: [name, "yes" / "no" / "open", reason]."""
    minutes, dx = run["times"]["wall"] / 60, 120000 / run["n"]
    full, gpu = run["hours"] == 48, run["version"] == "cuda"
    rows = [
        ["R1 Time", ("yes" if minutes <= 60 else "no") if full else "open",
         f"{duration(run['times']['wall'])} on this computer; the limit is 60 minutes" if full else f"only {run['hours']} of 48 hours were simulated"],
        ["R2 Resolution", "yes" if dx <= 100 else "open" if dx <= 250 else "no",
         f"{dx:.0f} m cells; the client asks for 100 m near schools and accepts 250 m for district statistics"],
        ["R3 Uncertainty", "yes" if run["members"] >= 16 else "no", f"{count(run['members'], 'member')}; at least 16 are needed"],
        ["R4 Correctness", {"PASS": "yes", "FAIL": "no", "none": "open"}[checked["result"]],
         f"compare.py {checked['result']} against {checked['against']}: {checked['rows']} of {checked['of']} lines, "
         f"worst relative error {checked['worst']}" if checked["result"] != "none" else
         "no reference for this grid yet. Run the serial version once on this grid; 1 member is enough"],
        ["R5 Outputs", "yes" if files_ok else "no",
         "district statistics, exposure, top-20 hotspots and 1 km map are " + ("complete" if files_ok else "not complete")],
        ["R6 Resources", "yes" if not gpu or minutes <= 30 else "no",
         f"GPU used for {duration(run['times']['wall'])}; it is free for 30 minutes" if gpu else "the GPU was not used"]]
    return [{"name": name, "state": state, "why": why} for name, state, why in rows]


def forecast_results(run):
    """Everything the result page and the Word report need for one saved forecast."""
    folder, members, hours = os.path.join(RUNS, run["id"]), run["members"], run["hours"]
    rows = load(os.path.join(folder, STATS))
    with open(os.path.join(folder, MAP)) as f:
        grid = [[float(x) for x in line.split(",")] for line in f]
    hot_lines = sum(1 for _ in read_hotspots(folder))
    files_ok = (len(rows) == members * hours and hot_lines == 20 * members * hours
                and len(grid) == 120 and all(len(line) == 120 for line in grid))
    checked = check(os.path.join(folder, STATS), run["n"])
    return {"days": districts(rows, members, hours), "hourly": hourly(rows, members, hours, run["n"]),
            "test_run": members < 16 or hours < 48 or run["n"] < 480,      # no basis for an advisory
            "map": grid, "places": hotspot_places(folder, members * hours), "cutoffs": CUTOFFS,
            "requirements": requirements(run, checked, files_ok)}


def top20(run, member, hour):
    """The hotspot list of one member and hour."""
    return [{"rank": r, "x": x, "y": y, "c": c, "district": NAMES[int(y // 40) * 3 + int(x // 40)]}
            for m, h, r, x, y, c in read_hotspots(os.path.join(RUNS, run["id"])) if (m, h) == (member, hour)]
