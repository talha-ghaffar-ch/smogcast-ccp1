"""report.py -- write the Word report of one saved job (needs python-docx and matplotlib).

    forecast   advice per district, map, hourly chart, hotspots, requirements, run time
    timing     the table of run times with speedup and efficiency, and a chart
    tests      every test with its result
The numbers are the ones the page shows: they come from results.py and run.json.
"""
import io

import matplotlib
matplotlib.use("Agg")                  # draw into files, not on the screen
import matplotlib.pyplot as plt        # noqa: E402
from docx import Document              # noqa: E402
from docx.oxml import OxmlElement      # noqa: E402
from docx.oxml.ns import qn            # noqa: E402
from docx.shared import Cm, Pt         # noqa: E402

import results                         # noqa: E402
from jobs import VERSIONS, count       # noqa: E402

TEAM = "Talha Ghaffar (F2023266045), Filzah Khan Niazi (F2023266840), Syeda Maria Rizvi (F2023266027)"
ADVICE = {"CLOSE": "Close schools", "WARN": "Warn", "none": "No action"}
COLORS = {"Close schools": "F4B6B6", "Warn": "FDE3A7", "PASS": "D5EDD8", "FAIL": "F4B6B6", "Met": "D5EDD8", "Not met": "F4B6B6"}


PARTS = {"stencil": "Time steps", "host": "Inputs of each hour", "halo": "Halo messages", "reduce": "Hourly statistics",
         "output": "Writing files"}


def table(doc, head, rows, widths=None):
    """A table with a header row that repeats on every page. Cells in COLORS are shaded."""
    t = doc.add_table(rows=1, cols=len(head), style="Table Grid")
    for cell, text in zip(t.rows[0].cells, head):
        cell.paragraphs[0].add_run(text).bold = True
    repeat = OxmlElement("w:tblHeader")
    t.rows[0]._tr.get_or_add_trPr().append(repeat)
    for row in rows:
        for cell, value in zip(t.add_row().cells, row):
            cell.text = str(value)
            if value in COLORS:
                shade = OxmlElement("w:shd")
                shade.set(qn("w:val"), "clear")
                shade.set(qn("w:fill"), COLORS[value])
                cell._tc.get_or_add_tcPr().append(shade)
    for row in t.rows:
        for k, cell in enumerate(row.cells):
            if widths:
                cell.width = Cm(widths[k])
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(1)
                for run in p.runs:
                    run.font.size = Pt(9)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def picture(doc, fig, width):
    image = io.BytesIO()
    fig.savefig(image, dpi=180, bbox_inches="tight")
    plt.close(fig)
    image.seek(0)
    doc.add_picture(image, width=Cm(width))


def draw_map(grid):
    fig, ax = plt.subplots(figsize=(5.2, 4.4))
    shown = ax.imshow([[100 * p for p in line] for line in grid], origin="lower", extent=(0, 120, 0, 120),
                      cmap="Oranges", vmin=0, vmax=100)
    for km in (40, 80):
        ax.axhline(km, color="black", lw=0.6)
        ax.axvline(km, color="black", lw=0.6)
    ax.set(xlabel="km from the west edge", ylabel="km from the south edge")
    fig.colorbar(shown, label="chance of going above 250 µg/m³ (%)")
    return fig


def draw_districts(means):
    """Nine small charts, placed like the districts on the map."""
    fig, axes = plt.subplots(3, 3, figsize=(8, 5), sharex=True, sharey=True)
    for d, series in enumerate(means):
        ax, hours = axes[2 - d // 3][d % 3], range(1, len(series) + 1)
        ax.fill_between(hours, [v[0] for v in series], [v[2] for v in series], color="#257de0", alpha=0.2, lw=0)
        ax.plot(hours, [v[1] for v in series], color="#257de0", lw=1.6)
        for limit in (150, 250):
            ax.axhline(limit, color="#666666", lw=0.8, ls="--")
        ax.set_title(results.NAMES[d], fontsize=9)
    fig.supxlabel("forecast hour", fontsize=9)
    fig.supylabel("district mean, µg/m³", fontsize=9)
    fig.tight_layout()
    return fig


def forecast(doc, run):
    r = results.forecast_results(run)
    doc.add_paragraph(f"Grid {run['tier']} ({120000 / run['n']:.0f} m cells), {count(run['members'], 'wind scenario')} (members), "
                      f"{count(run['hours'], 'hour')}, {version(run)}.")
    if r["test_run"]:
        doc.add_paragraph().add_run("This is a test run, not a basis for an advisory: see the requirements below.").bold = True

    doc.add_heading("Advice per district", 1)
    head, rows = ["District"], [[name] for name in results.NAMES]
    for day in r["days"]:
        head += [day["title"], "Above 250", "Above 150"]
        for row, d in zip(rows, day["districts"]):
            row += [ADVICE[d["advice"][1]], f"{d['above250']} of {run['members']}", f"{d['above150']} of {run['members']}"]
    table(doc, head, rows)
    doc.add_paragraph("Close: at least half of the members put the district mean above 250 µg/m³ in at least one hour. "
                      "Warn: the same for 150 µg/m³.")
    unsure = [f"{d['name']} ({day['title'].lower()})" for day in r["days"] for d in day["districts"] if len(set(d["advice"])) > 1]
    doc.add_paragraph("With a limit of 30% or 70% of the members instead of half, the advice would change in: " + ", ".join(unsure) + "."
                      if unsure else "The advice is the same with a limit of 30%, 50% or 70% of the members.")

    doc.add_heading("Where PM2.5 may go above 250 µg/m³", 1)
    picture(doc, draw_map(r["map"]), 11)
    doc.add_paragraph("For every 1 km square: the share of members whose highest hourly value is above 250 µg/m³. "
                      "The lines are the borders of the nine districts.")
    doc.add_heading("Hour by hour", 1)
    picture(doc, draw_districts(r["hourly"]["means"]), 16)
    peak = max(r["hourly"]["exposure"], key=lambda v: v[1])
    doc.add_paragraph("Line: the middle member. Shaded: from the lowest to the highest member. Dashed: the limits 150 and 250. "
                      f"The exposure weighted by population is highest in hour {r['hourly']['exposure'].index(peak) + 1}: "
                      f"{peak[1]:.0f} µg/m³ ({peak[0]:.0f} to {peak[2]:.0f} over the members).")
    doc.add_heading("Hotspots", 1)
    doc.add_paragraph("The 1 km squares that are most often among the 20 highest cells, over all members and hours:")
    table(doc, ["km from west", "km from south", "District", "Among the top 20", "Highest µg/m³"],
          [[p["x"], p["y"], p["district"], f"{p['percent']:.1f}% of the lists", round(p["highest"])] for p in r["places"]])
    doc.add_heading("Requirements of the brief", 1)
    words = {"yes": "Met", "no": "Not met", "open": "Open"}
    table(doc, ["Requirement", "Result", "Why"], [[q["name"], words[q["state"]], q["why"]] for q in r["requirements"]], [3.2, 2, 11])
    doc.add_heading("Run time and how to repeat this run", 1)
    rows = [["Whole program, measured from outside", f"{run['times']['wall']:.3f}"]]
    table(doc, ["Part", "Seconds"], rows + [[text, f"{run['times'][key]:.3f}"] for key, text in PARTS.items()], [9, 3])
    threads = f" with OMP_NUM_THREADS={run['workers']}" if run["version"] == "omp" else ""
    doc.add_paragraph(f"Command{threads}: {run['command']}")


def version(row):
    workers = {"omp": ", " + count(row["workers"], "thread"), "mpi": ", " + count(row["workers"], "process")}.get(row["version"], "")
    return VERSIONS[row["version"]] + workers + (", with the Phase 3 optimisation" if row["optimized"] else "")


def timing(doc, run):
    compared = {"versions": "The speedup compares with the serial version.",
                "strong": "Every row has the same grid. The speedup compares with 1 worker.",
                "weak": "The grid grows with the workers. The efficiency compares the time of one step (stencil and halo messages) with 1 worker."}[run["study"]]
    doc.add_paragraph(f"Grid {run['tier']}, {count(run['members'], 'member')}, {count(run['hours'], 'hour')}. Method: one warm-up run that is not counted, then "
                      f"{count(run['reps'], 'timed run')} of each row, taking turns. {compared}")
    names = [version(r) + (f", {r['n']} x {r['n']} cells" if run["study"] == "weak" else "") for r in run["rows"]]
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(names) + 1))
    bars = ax.barh(names, [r["total"] for r in run["rows"]], color="#257de0", height=0.6)
    ax.bar_label(bars, [f" {r['total']:.2f} s" for r in run["rows"]])
    ax.invert_yaxis()
    ax.margins(x=0.12)
    ax.set_xlabel("fastest run, seconds")
    ax.spines[["top", "right"]].set_visible(False)
    picture(doc, fig, 16)
    checks = {"none": "no reference"}
    table(doc, ["Version", "Fastest (s)", "Median (s)", "Speedup", "Efficiency", "Result check"],
          [[name, f"{r['total']:.3f}", f"{r['median']:.3f}", f"{r['speedup']:.2f}", "-" if r["efficiency"] is None else f"{100 * r['efficiency']:.0f}%",
            checks.get(r["check"]["result"], r["check"]["result"])] for name, r in zip(names, run["rows"])], [6.2, 2, 2, 1.8, 2, 2.4])
    doc.add_paragraph("Result check: the instructor's compare.py with a relative tolerance of 1e-9.")
    doc.add_paragraph("Where the time went, in seconds of the fastest run:")
    table(doc, ["Version"] + list(PARTS.values()), [[name] + [f"{r[key]:.3f}" for key in PARTS] for name, r in zip(names, run["rows"])],
          [6.2, 2, 2, 2, 2.1, 2.1])


def tests(doc, run):
    doc.add_paragraph(f"{run['passed']} of {len(run['lines'])} tests passed. The tests are those of tests/run_tests.py"
                      + (", with the Phase 3 optimisations on." if run["optimized"] else "."))
    table(doc, ["Result", "Test"], [[line[:4], " ".join(line[4:].split())] for line in run["lines"]], [2, 14.5])


def write(run, path):
    doc = Document()
    doc.core_properties.author, doc.core_properties.title = "Talha Ghaffar, Filzah Khan Niazi, Syeda Maria Rizvi", run["title"]
    section, style = doc.sections[0], doc.styles["Normal"]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.2)
    section.top_margin = section.bottom_margin = Cm(2)
    style.font.name, style.font.size, style.paragraph_format.space_after = "Calibri", Pt(10.5), Pt(6)
    doc.add_heading("SmogCast: " + run["title"][0].lower() + run["title"][1:], 0)
    doc.add_paragraph(f"{run['date']}. Computer: {run['machine']}.\nTeam: {TEAM}.\n"
                      "All data come from the instructor's synthetic generator; this is not a real forecast.")
    {"forecast": forecast, "timing": timing, "tests": tests}[run["kind"]](doc, run)
    doc.save(path)
