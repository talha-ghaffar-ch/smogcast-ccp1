"""figures_phase1.py -- draw the figures of the Phase 1 report.

    python scripts/figures_phase1.py          (needs matplotlib and numpy)

Reads the measured data in results/phase1/ and writes the PNG files into
docs/figures/phase1/. Nothing else is read or written.

The shared look lives in apply_style() and COLORS, so later figures (for example
those of Phase 3) can match the report:

    from figures_phase1 import apply_style, COLORS, new_figure, save
    apply_style()
    fig = new_figure(2.8)            # 6.3 in wide, 2.8 in high
    ...
    save(fig, "phase1/gpu.png")

Colour rules used throughout:
  * parts of a run: COLORS["stencil"], ["host"], ["reduce"], ["output"]
    (stacked in that order, so neighbours stay colour-blind safe)
  * tiers: COLORS["S"], ["M"], ["L"], ["XL"], one blue ramp, light = coarse, dark = fine
  * any other set of series: COLORS["cmp1"], ["cmp2"], ["cmp3"], in that order
  * magnitude maps: seq_cmap() (one blue ramp, light = low)
  * reference lines (budgets, thresholds, ideal): dashed, COLORS["ink2"]
  * text is never coloured like the data: COLORS["ink"] for values, COLORS["ink2"] for the rest
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib import font_manager, ticker  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, to_rgb  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.transforms import blended_transform_factory, offset_copy  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results" / "phase1"
OUT = ROOT / "docs" / "figures"

WIDTH_IN = 6.3          # A4 with 2.5 cm margins
DPI = 220
R1_BUDGET_S = 3300.0    # R1: product inside 55 minutes of compute

# ---------------------------------------------------------------------------
# Shared style
# ---------------------------------------------------------------------------
COLORS = {
    # chart chrome and text
    "surface": "#ffffff",
    "ink": "#191919",        # values and other primary text
    "ink2": "#666666",       # ticks, axis titles, legend, notes, reference lines
    "grid": "#e7e7e7",       # hairline gridlines
    "axis": "#c2c2c2",       # baselines and axis lines
    "band": "#efefef",       # shaded tolerance bands
    "on_fill": "#ffffff",    # text inside a dark or mid fill
    "on_light": "#0b0b0b",   # text inside a light fill (yellow, light blue)
    # parts of a run
    "stencil": "#f47230",    # orange
    "host": "#00b894",       # aqua: hourly source field + ghost cells
    "reduce": "#f2a600",     # yellow: statistics + peak
    "output": "#ee7fac",     # magenta: output lines (+ per-member set-up)
    # tiers, ordinal blue ramp
    "S": "#84b9f3",          # 1 km
    "M": "#338ced",          # 250 m
    "L": "#1b64be",          # 100 m
    "XL": "#0e3d7e",         # 50 m
    # other comparisons, used in this order
    "cmp1": "#008a17",       # green
    "cmp2": "#6a4ce2",       # violet
    "cmp3": "#ec4647",       # red
}

# one-hue sequential ramp for magnitude (steps 100 ... 700)
SEQ_BLUE = ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced",
            "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]

PART_KEYS = ("stencil", "host", "reduce", "output")
TIER_KEYS = ("S", "M", "L", "XL")
TIER_RES = {"S": "1 km", "M": "250 m", "L": "100 m", "XL": "50 m"}

_FONT_CHOICES = ("Calibri", "Segoe UI", "DejaVu Sans")


def _available_fonts():
    names = {f.name for f in font_manager.fontManager.ttflist}
    found = [f for f in _FONT_CHOICES if f in names]
    return found or ["DejaVu Sans"]


def apply_style():
    """Set the report-wide matplotlib style. Call once before drawing."""
    fonts = _available_fonts()
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": fonts + ["DejaVu Sans"],
        "font.size": 9.5,
        "mathtext.fontset": "custom",
        "mathtext.rm": fonts[0],
        "mathtext.it": fonts[0] + ":italic",
        "mathtext.bf": fonts[0] + ":bold",
        "text.color": COLORS["ink"],
        "axes.unicode_minus": True,
        "axes.facecolor": COLORS["surface"],
        "axes.edgecolor": COLORS["axis"],
        "axes.linewidth": 0.8,
        "axes.labelsize": 9.5,
        "axes.labelcolor": COLORS["ink2"],
        "axes.labelpad": 4.0,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": False,
        "axes.axisbelow": True,
        "grid.color": COLORS["grid"],
        "grid.linewidth": 0.7,
        "grid.linestyle": "-",
        "xtick.color": COLORS["axis"],
        "ytick.color": COLORS["axis"],
        "xtick.labelcolor": COLORS["ink2"],
        "ytick.labelcolor": COLORS["ink2"],
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.minor.size": 1.8,
        "ytick.minor.size": 1.8,
        "xtick.minor.width": 0.6,
        "ytick.minor.width": 0.6,
        "legend.fontsize": 9,
        "legend.frameon": False,
        "legend.labelcolor": COLORS["ink2"],
        "legend.handlelength": 1.0,
        "legend.handleheight": 0.8,
        "legend.handletextpad": 0.5,
        "legend.columnspacing": 1.5,
        "legend.borderaxespad": 0.0,
        "lines.linewidth": 1.6,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "lines.dash_capstyle": "butt",
        "patch.linewidth": 0.0,
        "figure.facecolor": COLORS["surface"],
        "figure.dpi": DPI,
        "savefig.dpi": DPI,
        "savefig.facecolor": COLORS["surface"],
    })


def seq_cmap():
    """Sequential colormap (light = low, dark = high) for maps and heatmaps."""
    return LinearSegmentedColormap.from_list("smogcast_blue", SEQ_BLUE)


def ink_on(fill):
    """Text colour for a label printed inside a coloured fill."""
    def lum(c):
        ch = np.array(to_rgb(c))
        ch = np.where(ch <= 0.04045, ch / 12.92, ((ch + 0.055) / 1.055) ** 2.4)
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    contrast_with_white = 1.05 / (lum(fill) + 0.05)
    return COLORS["on_fill"] if contrast_with_white >= 2.3 else COLORS["on_light"]


def new_figure(height_in, width_in=WIDTH_IN):
    return plt.figure(figsize=(width_in, height_in))


def set_margins(fig, left, right, top, bottom, wspace=None):
    """Margins in inches (keeps the figure exactly width_in wide)."""
    w, h = fig.get_size_inches()
    kw = dict(left=left / w, right=1 - right / w, top=1 - top / h, bottom=bottom / h)
    if wspace is not None:
        kw["wspace"] = wspace
    fig.subplots_adjust(**kw)


def save(fig, name):
    path = OUT / name
    fig.savefig(path, dpi=DPI, facecolor=COLORS["surface"])
    plt.close(fig)
    return path


def top_legend(fig, ax, handles, labels, ncol=None, y_pad_in=0.08, x=None, edge_in=0.06):
    """One-row legend above the plot, left-aligned with the plot area. If it would run
    past the right edge of the figure it is moved left (never clipped)."""
    w, h = fig.get_size_inches()
    pos = ax.get_position()
    x0 = pos.x0 if x is None else x
    y0 = pos.y1 + y_pad_in / h
    leg = fig.legend(handles, labels, loc="lower left", ncol=ncol or len(handles),
                     bbox_to_anchor=(x0, y0), bbox_transform=fig.transFigure)
    bb = leg.get_window_extent(_renderer(fig))
    right_px = fig.dpi * (w - edge_in)
    if bb.x1 > right_px:
        shift = (bb.x1 - right_px) / (fig.dpi * w)
        leg.set_bbox_to_anchor((max(edge_in / w, x0 - shift), y0), transform=fig.transFigure)
    return leg


def swatch(key):
    return Patch(facecolor=COLORS.get(key, key), edgecolor="none")


def _renderer(fig):
    return fig.canvas.get_renderer()


def text_in_bar(ax, x0, x1, y, s, fill, fontsize=8.5, pad_pt=3.5, ha="left"):
    """Print s inside the horizontal bar segment [x0, x1] at row y, at its leading
    edge, only if it fits with padding on both sides. Returns True when printed."""
    fig = ax.figure
    if ha == "left":
        tr, xx = offset_copy(ax.transData, fig=fig, x=pad_pt, y=0, units="points"), x0
    else:
        tr, xx = offset_copy(ax.transData, fig=fig, x=-pad_pt, y=0, units="points"), x1
    t = ax.text(xx, y, s, transform=tr, ha=ha, va="center", fontsize=fontsize,
                color=ink_on(fill))
    seg_px = abs(np.diff(ax.transData.transform([(x0, y), (x1, y)])[:, 0])[0])
    need_px = t.get_window_extent(_renderer(fig)).width + 2 * pad_pt * fig.dpi / 72
    if need_px > seg_px:
        t.remove()
        return False
    return True


def text_width_pt(fig, s, fontsize):
    t = fig.text(0, 0, s, fontsize=fontsize)
    w = t.get_window_extent(_renderer(fig)).width * 72 / fig.dpi
    t.remove()
    return w


def fmt(v, d):
    """Fixed decimals with a true minus sign; -0.0 prints as 0.0."""
    s = f"{v:.{d}f}"
    if float(s) == 0:
        s = s.lstrip("-")
    return s.replace("-", "−")


def stack_segments(ax, y, values, keys, height, gap_pt=1.2):
    """Draw one stacked horizontal bar; returns [(key, x0, x1)]."""
    out, left = [], 0.0
    for k, v in zip(keys, values):
        ax.barh(y, v, left=left, height=height, color=COLORS[k],
                edgecolor=COLORS["surface"], linewidth=gap_pt, zorder=2)
        out.append((k, left, left + v))
        left += v
    return out


# ---------------------------------------------------------------------------
# Data (all from ../../results)
# ---------------------------------------------------------------------------
def load_summary():
    with open(RESULTS / "timings_summary.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        out[r["label"]] = {k: (float(v) if re.fullmatch(r"-?[\d.]+(e-?\d+)?", v or "") else v)
                           for k, v in r.items()}
    return out


def load_model():
    with open(RESULTS / "model.json") as f:
        return json.load(f)


def load_bwbench():
    out = {}
    with open(RESULTS / "bwbench.txt") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            tier, n, elems, mb, ns, gb24, gb32 = line.split()
            out[tier] = {"MB": float(mb), "ns": float(ns), "GBps24": float(gb24),
                         "GBps32": float(gb32)}
    return out


def load_agreement():
    """{('S','M'): {'mean>150': 99.31, ...}, ...}"""
    out = {}
    for path in sorted(RESULTS.glob("tier_agreement_*.txt")):
        text = path.read_text()
        head = re.match(r"\s*(\w+) vs (\w+):", text)
        pair = (head.group(1), head.group(2))
        out[pair] = {m.group(1): float(m.group(2))
                     for m in re.finditer(r"((?:mean|max)>\d+)\s+agree\s+([\d.]+)%", text)}
    return out


def load_probmap():
    return np.loadtxt(RESULTS / "probmap_S.csv", delimiter=",")


RUNS = [  # (label in results, row label in the report)
    ("S_n120_M32", "S, 32 members, 48 h"),
    ("M_n480_M4", "M, 4 members, 48 h"),
    ("L_n1200_M1", "L, 1 member, 48 h"),
    ("XL_n2400_M1_4h", "XL, 1 member, 4 h"),
    ("XL_n2400_M1_48h", "XL, 1 member, 48 h (1 run)"),
]
RUN_TIER = {"S_n120_M32": "S", "M_n480_M4": "M", "L_n1200_M1": "L",
            "XL_n2400_M1_4h": "XL", "XL_n2400_M1_48h": "XL"}

# ---------------------------------------------------------------------------
# Numbers as printed in the report, to flag any disagreement with results/phase1/
# ---------------------------------------------------------------------------
REPORT = {
    "Table 1.1 serial min": {("S", 16): 0.1, ("S", 32): 0.1, ("M", 16): 1.2, ("M", 32): 2.5,
                             ("L", 16): 15.2, ("L", 32): 30.4, ("XL", 16): 135.4,
                             ("XL", 32): 270.9},
    "Table 1.1 speedup": {("XL", 16): 2.5, ("XL", 32): 4.9},
    "Table 4.1 shares %": {  # stencil, host, reduce, output, init
        "S_n120_M32": (10.6, 79.3, 9.3, 0.8, 0.0), "M_n480_M4": (38.7, 54.8, 6.4, 0.1, 0.0),
        "L_n1200_M1": (69.0, 27.7, 3.3, 0.1, 0.0), "XL_n2400_M1_4h": (85.0, 13.0, 1.6, 0.3, 0.1),
        "XL_n2400_M1_48h": (85.9, 12.6, 1.5, 0.0, 0.0)},
    "Table 3.3 ns/update": {"S_n120_M32": 1.218, "M_n480_M4": 1.495, "L_n1200_M1": 1.777,
                            "XL_n2400_M1_4h": 1.862, "XL_n2400_M1_48h": 1.976},
    "Table 4.3 floor ns": {"S": 0.559, "M": 0.677, "L": 1.333, "XL": 1.428},
    "Table 4.3 MB": {"S": 0.4, "M": 5.6, "L": 34.7, "XL": 138.5},
    "Table 4.5 A err %": {"S_n120_M32": -0.0, "M_n480_M4": -7.7, "L_n1200_M1": -17.2,
                          "XL_n2400_M1_4h": -20.1, "XL_n2400_M1_48h": -24.1},
    "Table 4.6 B err %": {"S_n120_M32": -0.0, "M_n480_M4": -7.7, "L_n1200_M1": 0.0,
                          "XL_n2400_M1_4h": 1.6, "XL_n2400_M1_48h": -3.4},
    "Table 4.5 A pred s": {"S_n120_M32": 6.38, "M_n480_M4": 17.20, "L_n1200_M1": 47.16,
                           "XL_n2400_M1_4h": 32.23, "XL_n2400_M1_48h": 386.67},
    "Table 4.6 B pred s": {"S_n120_M32": 6.38, "M_n480_M4": 17.20, "L_n1200_M1": 56.98,
                           "XL_n2400_M1_4h": 41.00, "XL_n2400_M1_48h": 491.92},
    "Table 4.5 meas s": {"S_n120_M32": 6.39, "M_n480_M4": 18.63, "L_n1200_M1": 56.96,
                         "XL_n2400_M1_4h": 40.35, "XL_n2400_M1_48h": 509.13},
    "Table 4.7 f": {("S_n120_M32", "A"): 0.8945, ("S_n120_M32", "B"): 0.0084,
                    ("M_n480_M4", "A"): 0.6132, ("M_n480_M4", "B"): 0.0008,
                    ("L_n1200_M1", "A"): 0.3101, ("L_n1200_M1", "B"): 0.0007,
                    ("XL_n2400_M1_48h", "A"): 0.1414, ("XL_n2400_M1_48h", "B"): 0.0006},
    "Table 4.7 p=32": {("S_n120_M32", "A"): 1.11, ("S_n120_M32", "B"): 25.41,
                       ("M_n480_M4", "A"): 1.60, ("M_n480_M4", "B"): 31.18,
                       ("L_n1200_M1", "A"): 3.02, ("L_n1200_M1", "B"): 31.30,
                       ("XL_n2400_M1_48h", "A"): 5.94, ("XL_n2400_M1_48h", "B"): 31.46},
    "Table 4.8 agree %": {("S", "M"): (99.31, 99.83, 96.93, 94.50),
                          ("M", "L"): (100.00, 100.00, 99.31, 97.45),
                          ("S", "L"): (99.54, 100.00, 96.53, 91.67)},
    "Table 3.4 s": {  # stencil, host, reduce, output, total
        "S_n120_M32": (0.674, 5.06, 0.594, 0.053, 6.39),
        "S_n120_M32_O2": (1.176, 4.95, 0.628, 0.054, 6.81),
        "S_n120_M32_O0": (8.221, 6.10, 1.071, 0.055, 15.46),
        "S_n120_M32_fullproduct": (0.672, 5.05, 0.631, 0.176, 6.53)},
}

DECISIONS = ("mean>150", "mean>250", "max>150", "max>250")


def _decimals(x):
    s = repr(float(x))
    return len(s.split(".")[1]) if "." in s and not s.endswith(".0") else 1


def check_against_report(summary, model, bw, agree):
    """Print every place where results/phase1/ does not round to the report's number."""
    problems = []

    def cmp(where, measured, printed, decimals=None):
        d = _decimals(printed) if decimals is None else decimals
        if abs(measured - printed) > 0.5 * 10 ** (-d) + 1e-9:
            problems.append(f"{where}: results give {measured:.6g}, report prints {printed}")

    feas = {(r["tier"], r["M"]): r["serial_s"] for r in model["feasibility"]}
    for key, v in REPORT["Table 1.1 serial min"].items():
        cmp(f"Table 1.1 {key}", feas[key] / 60, v, 1)
    for key, v in REPORT["Table 1.1 speedup"].items():
        cmp(f"Table 1.1 speedup {key}", feas[key] / R1_BUDGET_S, v, 1)
    tiers = {t["label"]: t for t in model["tiers"]}
    for lab, vals in REPORT["Table 4.1 shares %"].items():
        fr = tiers[lab]["fractions"]
        for k, v in zip(("stencil", "host", "reduce", "output", "init"), vals):
            cmp(f"Table 4.1 {lab} {k}", 100 * fr[k], v, 1)
    for lab, v in REPORT["Table 3.3 ns/update"].items():
        cmp(f"Table 3.3 {lab} ns", summary[lab]["ns_per_update_min"], v, 3)
    for t, v in REPORT["Table 4.3 floor ns"].items():
        cmp(f"Table 4.3 {t} floor", bw[t]["ns"], v, 3)
    for t, v in REPORT["Table 4.3 MB"].items():
        cmp(f"Table 4.3 {t} MB", bw[t]["MB"], v, 1)
    for name, key, field in (("Table 4.5 A err %", "model_A", "err_total"),
                             ("Table 4.6 B err %", "model_B", "err_total"),
                             ("Table 4.5 A pred s", "model_A", "T_pred_s"),
                             ("Table 4.6 B pred s", "model_B", "T_pred_s"),
                             ("Table 4.5 meas s", "model_A", "T_meas_s")):
        rows = {r["label"]: r for r in model[key]}
        for lab, v in REPORT[name].items():
            val = rows[lab][field] * (100 if field == "err_total" else 1)
            cmp(f"{name} {lab}", val, v, 1 if field == "err_total" else 2)
    am = {(r["label"], r["case"]): r for r in model["amdahl"]}
    for key, v in REPORT["Table 4.7 f"].items():
        cmp(f"Table 4.7 f {key}", am[key]["f"], v, 4)
    for key, v in REPORT["Table 4.7 p=32"].items():
        cmp(f"Table 4.7 p=32 {key}", am[key]["bounds"]["32"], v, 2)
    for pair, vals in REPORT["Table 4.8 agree %"].items():
        for d, v in zip(DECISIONS, vals):
            cmp(f"Table 4.8 {pair} {d}", agree[pair][d], v, 2)
    for lab, vals in REPORT["Table 3.4 s"].items():
        r = summary[lab]
        for k, v in zip(("stencil", "host", "reduce", "output", "total"), vals):
            cmp(f"Table 3.4 {lab} {k}", r[f"{k}_min"], v)
    if problems:
        print("MISMATCHES between results/phase1/ and the report tables:")
        for p in problems:
            print("  " + p)
    else:
        print("results/phase1/ agree with the report tables (every number rounds to the printed one)")
    return problems


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------
LEGEND_PARTS = ["Stencil", "Host (source + ghosts)", "Reduce (statistics + peak)", "Output"]


def fig_time_shares(model):
    """100% stacked bars: share of the timed region per run (Table 4.1)."""
    tiers = {t["label"]: t for t in model["tiers"]}
    fig = new_figure(2.9)
    set_margins(fig, left=1.50, right=0.98, top=0.62, bottom=0.45)
    ax = fig.add_subplot(111)
    ax.set_xlim(0, 100)
    n = len(RUNS)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_yticks(range(n), [lab for _, lab in RUNS])
    ax.tick_params(axis="y", length=0, pad=6)
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_locator(ticker.MultipleLocator(25))
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="x")
    ax.set_xlabel("Share of the timed region (official build, one core, fastest run)")

    # small parts: printed in two columns to the right of the bars
    trans = blended_transform_factory(ax.transAxes, ax.transData)
    ax_w_in = ax.get_position().width * WIDTH_IN
    col_x = (1.0 + 0.47 / ax_w_in, 1.0 + 0.92 / ax_w_in)
    for i, (lab, _) in enumerate(RUNS):
        fr = tiers[lab]["fractions"]
        # per-member set-up (init, at most 0.1%) is drawn inside the output segment
        vals = [100 * fr["stencil"], 100 * fr["host"], 100 * fr["reduce"],
                100 * (fr["output"] + fr["init"])]
        segs = stack_segments(ax, i, vals, PART_KEYS, height=0.58)
        for (k, x0, x1), v in zip(segs[:2], vals[:2]):
            text_in_bar(ax, x0, x1, i, f"{fmt(v, 1)}%", COLORS[k], pad_pt=2.5)
        for cx, key in zip(col_x, ("reduce", "output")):
            ax.text(cx, i, f"{fmt(100 * fr[key], 1)}%", transform=trans, ha="right",
                    va="center", fontsize=9, color=COLORS["ink"], clip_on=False)
    for cx, name in zip(col_x, ("Reduce", "Output")):
        ax.annotate(name, (cx, -0.5), xycoords=trans, xytext=(0, 1), textcoords="offset points",
                    ha="right", va="bottom", fontsize=9, color=COLORS["ink2"],
                    annotation_clip=False)
    top_legend(fig, ax, [swatch(k) for k in PART_KEYS], LEGEND_PARTS, y_pad_in=0.25)
    return save(fig, "phase1/time_shares.png")


def fig_serial_product(model):
    """Serial time of the full 48-hour product per tier and member count (Table 1.1)."""
    feas = {(r["tier"], r["M"]): r["serial_s"] for r in model["feasibility"]}
    rows = [(t, m) for t in TIER_KEYS for m in (16, 32)]
    ypos, y = [], 0.0
    for i, (t, m) in enumerate(rows):
        ypos.append(y)
        y += 1.0 if m == 16 else 1.55
    fig = new_figure(3.0)
    set_margins(fig, left=1.55, right=1.30, top=0.40, bottom=0.48)
    ax = fig.add_subplot(111)
    ax.set_xscale("log")
    x0 = 0.02
    ax.set_xlim(x0, 400)
    ax.set_ylim(ypos[-1] + 0.6, ypos[0] - 0.6)
    ax.set_yticks(ypos, [f"{m} members" for t, m in rows])
    ax.tick_params(axis="y", length=0, pad=6)
    # tier names in a column at the left edge of the figure
    ft = blended_transform_factory(fig.transFigure, ax.transData)
    for k, t in enumerate(TIER_KEYS):
        ymid = (ypos[2 * k] + ypos[2 * k + 1]) / 2
        ax.text(0.06 / WIDTH_IN, ymid, f"{t} ({TIER_RES[t]})", transform=ft, ha="left",
                va="center", fontsize=9.5, color=COLORS["ink"])
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_locator(ticker.FixedLocator([0.1, 1, 10, 100]))
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.xaxis.set_minor_locator(ticker.LogLocator(subs=np.arange(2, 10)))
    ax.xaxis.set_minor_formatter(ticker.NullFormatter())
    ax.grid(axis="x", which="major")
    ax.set_xlabel("Serial time of the 48-hour product on one laptop core (minutes, log scale)")

    # reference lines: R1 budget (55 min) and the full 60-minute window
    ax.axvline(R1_BUDGET_S / 60, color=COLORS["ink2"], lw=1.2, ls=(0, (5, 3)), zorder=3)
    ax.axvline(60, color=COLORS["axis"], lw=0.9, ls=(0, (1.5, 2)), zorder=3)
    yt = blended_transform_factory(ax.transData, ax.transAxes)
    ax.text(R1_BUDGET_S / 60, 1.02, "R1 budget 55 min (3,300 s) ", transform=yt, ha="right",
            va="bottom", fontsize=9, color=COLORS["ink2"])
    ax.text(60, 1.02, " 60-min window", transform=yt, ha="left", va="bottom", fontsize=9,
            color=COLORS["ink2"])

    r = _renderer(fig)
    for yy, (t, m) in zip(ypos, rows):
        s = feas[(t, m)]
        minutes = s / 60
        ax.barh(yy, minutes - x0, left=x0, height=0.62, color=COLORS[t], zorder=2)
        label = f"{s:.1f} s" if minutes < 0.5 else f"{minutes:.1f} min"
        tr = offset_copy(ax.transData, fig=fig, x=4, y=0, units="points")
        # white box so a reference line running behind the label does not cross the text
        txt = ax.text(minutes, yy, label, transform=tr, ha="left", va="center", fontsize=9,
                      color=COLORS["ink"], clip_on=False, zorder=5,
                      bbox=dict(boxstyle="square,pad=0.12", fc=COLORS["surface"], ec="none"))
        if s > R1_BUDGET_S:
            w = txt.get_window_extent(r).width * 72 / fig.dpi
            tr2 = offset_copy(ax.transData, fig=fig, x=4 + w + 5, y=0, units="points")
            ax.text(minutes, yy, f"needs {s / R1_BUDGET_S:.1f}×", transform=tr2,
                    ha="left", va="center", fontsize=9, color=COLORS["ink2"], clip_on=False)
    return save(fig, "phase1/serial_product.png")


def fig_cost_per_update(summary, bw):
    """Measured stencil cost per update vs the one-core memory floor (Tables 3.3, 4.3)."""
    rows = [("S", "S_n120_M32", "L2/L3 cache"), ("M", "M_n480_M4", "L3 cache"),
            ("L", "L_n1200_M1", "DRAM"), ("XL", "XL_n2400_M1_4h", "DRAM")]
    fig = new_figure(2.7)
    set_margins(fig, left=1.45, right=1.05, top=0.40, bottom=0.48)
    ax = fig.add_subplot(111)
    ax.set_xlim(0, 2.2)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_locator(ticker.MultipleLocator(0.5))
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: fmt(v, 1)))
    ax.grid(axis="x")
    ax.set_xlabel("Stencil cost (ns per cell update, one core)")
    lt = blended_transform_factory(ax.transAxes, ax.transData)
    for i, (t, lab, where) in enumerate(rows):
        meas = summary[lab]["ns_per_update_min"]
        floor = bw[t]["ns"]
        name = f"{t} ({TIER_RES[t]})" + (", 4 h runs" if t == "XL" else "")
        ax.annotate(name, (0, i), xycoords=lt, xytext=(-10, 1.5), textcoords="offset points",
                    ha="right", va="bottom", fontsize=9.5, color=COLORS["ink"])
        ax.annotate(f"{bw[t]['MB']:.1f} MB in {where}", (0, i), xycoords=lt,
                    xytext=(-10, -1.5),
                    textcoords="offset points", ha="right", va="top", fontsize=8.5,
                    color=COLORS["ink2"])
        ax.plot([floor, meas], [i, i], color=COLORS["axis"], lw=1.6, zorder=2,
                solid_capstyle="butt")
        ax.plot(floor, i, "o", ms=7.5, mfc=COLORS["surface"], mec=COLORS["ink2"], mew=1.4,
                zorder=3)
        ax.plot(meas, i, "o", ms=9, mfc=COLORS[t], mec=COLORS["surface"], mew=1.6, zorder=4)
        ax.annotate(fmt(floor, 3), (floor, i), xytext=(-8, 0), textcoords="offset points",
                    ha="right", va="center", fontsize=9, color=COLORS["ink2"])
        ax.annotate(fmt(meas, 3), (meas, i), xytext=(8, 0), textcoords="offset points",
                    ha="left", va="center", fontsize=9, color=COLORS["ink"])
    # what limits each tier (report Section 4.3)
    xb = 1.0 + 0.12 / (ax.get_position().width * WIDTH_IN)
    for (a, b), txt in (((0, 1), "limited by\nthe core"), ((2, 3), "limited by\nmemory")):
        ax.plot([xb, xb], [a - 0.25, b + 0.25], transform=lt, color=COLORS["axis"], lw=0.9,
                clip_on=False)
        ax.annotate(txt, (xb, (a + b) / 2), xycoords=lt, xytext=(6, 0),
                    textcoords="offset points", ha="left", va="center", fontsize=9,
                    color=COLORS["ink2"], linespacing=1.15)
    handles = [Line2D([], [], ls="none", marker="o", ms=8, mfc=COLORS["M"], mec=COLORS["surface"]),
               Line2D([], [], ls="none", marker="o", ms=7, mfc=COLORS["surface"],
                      mec=COLORS["ink2"], mew=1.3)]
    top_legend(fig, ax, handles, ["Measured stencil cost (fastest of 5 runs)",
                                  "Memory floor (one-core triad probe)"])
    return save(fig, "phase1/cost_per_update.png")


def fig_model_vs_measured(model):
    """Signed error of the predicted total time, model A and model B (Tables 4.5, 4.6)."""
    fig = new_figure(2.75)
    set_margins(fig, left=1.55, right=0.20, top=0.34, bottom=0.50, wspace=0.10)
    axes = fig.subplots(1, 2, sharey=True)
    fitted = {"model_A": {"S_n120_M32"}, "model_B": {"S_n120_M32", "L_n1200_M1"}}
    heads = {"model_A": "Model A: fitted on tier S only",
             "model_B": "Model B: fitted on tiers S and L"}
    n = len(RUNS)
    for ax, key in zip(axes, ("model_A", "model_B")):
        rows = {r["label"]: r for r in model[key]}
        ax.set_xlim(-35, 15)
        ax.set_ylim(n - 0.5, -0.5)
        ax.axvspan(-10, 10, color=COLORS["band"], zorder=0, lw=0)
        ax.axvline(0, color=COLORS["axis"], lw=0.9, zorder=1)
        ax.xaxis.set_major_locator(ticker.FixedLocator([-30, -20, -10, 0, 10]))
        ax.xaxis.set_major_formatter(ticker.FuncFormatter(
            lambda v, _: ("+" if v > 0 else "") + fmt(v, 0) + "%"))
        ax.grid(axis="x", zorder=0)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0, pad=6)
        for i, (lab, _) in enumerate(RUNS):
            e = 100 * rows[lab]["err_total"]
            ax.barh(i, e, height=0.58, color=COLORS[RUN_TIER[lab]], zorder=2)
            s = ("+" if round(e, 1) > 0 else "") + fmt(e, 1) + "%"
            if lab in fitted[key]:
                s += " (fitted)"
            neg = round(e, 1) < 0
            ax.annotate(s, (e, i), xytext=(-4 if neg else 4, 0), textcoords="offset points",
                        ha="right" if neg else "left", va="center", fontsize=9,
                        color=COLORS["ink2"] if lab in fitted[key] else COLORS["ink"])
        ax.text(0.0, 1.03, heads[key], transform=ax.transAxes, ha="left", va="bottom",
                fontsize=9.5, color=COLORS["ink"])
        ax.annotate("±10%", (-10, -0.5), xytext=(3, -2), textcoords="offset points",
                    ha="left", va="top", fontsize=8.5, color=COLORS["ink2"])
    axes[0].set_yticks(range(n), [lab for _, lab in RUNS])
    axes[1].tick_params(axis="y", left=False)
    pos0, pos1 = axes[0].get_position(), axes[1].get_position()
    fig.text((pos0.x0 + pos1.x1) / 2, 0.05 / fig.get_size_inches()[1],
             "Predicted minus measured total time (% of measured; negative = model too optimistic)",
             ha="center", va="bottom", fontsize=9.5, color=COLORS["ink2"])
    return save(fig, "phase1/model_vs_measured.png")


def fig_amdahl(model):
    """Amdahl upper bounds for plans A and B (Table 4.7)."""
    am = {(r["label"], r["case"]): r["f"] for r in model["amdahl"]}
    labs = {"S": "S_n120_M32", "M": "M_n480_M4", "L": "L_n1200_M1", "XL": "XL_n2400_M1_48h"}
    p = np.geomspace(1, 32, 256)
    fig = new_figure(3.1)
    left, right, gap = 0.55, 1.12, 1.02
    set_margins(fig, left=left, right=right, top=0.62, bottom=0.50,
                wspace=gap / ((WIDTH_IN - left - right - gap) / 2))
    axes = fig.subplots(1, 2)
    heads = {"A": "Plan A: stencil only in parallel",
             "B": "Plan B: all but output and set-up in parallel"}
    for ax, case in zip(axes, ("A", "B")):
        ax.set_xscale("log", base=2)
        ax.set_xlim(1, 32)
        ax.xaxis.set_major_locator(ticker.FixedLocator([1, 2, 4, 8, 16, 32]))
        ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}"))
        ax.xaxis.set_minor_locator(ticker.NullLocator())
        ax.grid(axis="both")
        ax.set_xlabel("Workers p")
        ax.text(0.0, 1.03, heads[case], transform=ax.transAxes, ha="left", va="bottom",
                fontsize=9.5, color=COLORS["ink"])
        if case == "B":
            ax.set_yscale("log", base=2)
            ax.set_ylim(1, 36)
            ax.yaxis.set_major_locator(ticker.FixedLocator([1, 2, 4, 8, 16, 32]))
            ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}"))
            ax.yaxis.set_minor_locator(ticker.NullLocator())
            # drawn over the tier lines: M, L and XL sit almost exactly on it
            ax.plot(p, p, color=COLORS["ink2"], lw=1.1, ls=(0, (4, 3)), zorder=5)
        else:
            ax.set_ylim(1, 6.6)
            ax.yaxis.set_major_locator(ticker.MultipleLocator(1))
        ax.set_ylabel("Speedup upper bound")
        for t in TIER_KEYS:
            f = am[(labs[t], case)]
            sp = 1.0 / (f + (1.0 - f) / p)
            ax.plot(p, sp, color=COLORS[t], lw=1.8, zorder=3, clip_on=False)
            ax.plot(p[-1], sp[-1], "o", ms=6.5, mfc=COLORS[t], mec=COLORS["surface"], mew=1.4,
                    zorder=4, clip_on=False)
        # end labels
        ends = {t: 1.0 / (am[(labs[t], case)] + (1 - am[(labs[t], case)]) / 32) for t in TIER_KEYS}
        if case == "A":
            for t in TIER_KEYS:
                ax.annotate(f"{t} {fmt(ends[t], 2)}", (32, ends[t]), xytext=(7, 0),
                            textcoords="offset points", ha="left", va="center", fontsize=9,
                            color=COLORS["ink"], annotation_clip=False)
        else:
            ax.annotate(f"S {fmt(ends['S'], 1)}", (32, ends["S"]), xytext=(7, -3),
                        textcoords="offset points", ha="left", va="center", fontsize=9,
                        color=COLORS["ink"], annotation_clip=False)
            lo, hi = min(ends[t] for t in ("M", "L", "XL")), max(ends[t] for t in ("M", "L", "XL"))
            ax.annotate(f"M, L, XL {fmt(lo, 1)}–{fmt(hi, 1)}", (32, hi), xytext=(7, 4),
                        textcoords="offset points", ha="left", va="center", fontsize=9,
                        color=COLORS["ink"], annotation_clip=False)
    handles = [Line2D([], [], color=COLORS[t], lw=1.8) for t in TIER_KEYS]
    labels = [f"{t} ({TIER_RES[t]})" for t in TIER_KEYS]
    labels[-1] = "XL (50 m, 48 h run)"
    handles.append(Line2D([], [], color=COLORS["ink2"], lw=1.1, ls=(0, (4, 3))))
    labels.append("Ideal, speedup = p (plan B)")
    top_legend(fig, axes[0], handles, labels, y_pad_in=0.27)
    return save(fig, "phase1/amdahl.png")


def fig_tier_agreement(agree):
    """Share of district-hours where two tiers make the same decision (Table 4.8)."""
    pairs = [("S", "M"), ("M", "L"), ("S", "L")]
    pair_cols = ["cmp1", "cmp2", "cmp3"]
    names = {("S", "M"): "S (1 km) vs M (250 m)", ("M", "L"): "M (250 m) vs L (100 m)",
             ("S", "L"): "S (1 km) vs L (100 m)"}
    dec_lab = {"mean>150": "District mean > 150", "mean>250": "District mean > 250",
               "max>150": "District max > 150", "max>250": "District max > 250"}
    fig = new_figure(2.9)
    set_margins(fig, left=0.55, right=0.95, top=0.40, bottom=0.55)
    ax = fig.add_subplot(111)
    base = 88.0
    ax.set_ylim(base, 101.0)
    ax.set_xlim(-0.55, len(DECISIONS) - 0.45)
    ax.yaxis.set_major_locator(ticker.FixedLocator([88, 90, 92, 94, 96, 98, 100]))
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="y")
    ax.set_ylabel("District-hours that agree")
    ax.set_xticks(range(len(DECISIONS)), [dec_lab[d] for d in DECISIONS])
    ax.tick_params(axis="x", length=0, pad=5)
    ax.set_xlabel("Decision (thresholds in µg/m³)")
    w, step = 0.27, 0.285
    for j, (pair, ck) in enumerate(zip(pairs, pair_cols)):
        for i, d in enumerate(DECISIONS):
            v = agree[pair][d]
            x = i + (j - 1) * step
            ax.bar(x, v - base, bottom=base, width=w, color=COLORS[ck], zorder=2)
            s = "100" if round(v, 2) == 100 else fmt(v, 2)
            # a label sitting on the 95% line gets a white backing so the line stops at it
            box = (dict(boxstyle="square,pad=0.05", fc=COLORS["surface"], ec="none")
                   if 93.5 < v < 95.5 else None)
            ax.annotate(s, (x, v), xytext=(0, 2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=8.5, color=COLORS["ink"], zorder=5,
                        bbox=box)
    ax.axhline(95, color=COLORS["ink2"], lw=1.2, ls=(0, (5, 3)), zorder=3)
    ax.annotate("A1 acceptance:\n95% agree", (1.0, 95), xycoords=("axes fraction", "data"),
                xytext=(6, 0), textcoords="offset points", ha="left", va="center", fontsize=9,
                color=COLORS["ink2"], annotation_clip=False, linespacing=1.1)
    top_legend(fig, ax, [swatch(c) for c in pair_cols], [names[p] for p in pairs])
    return save(fig, "phase1/tier_agreement.png")


def fig_probmap(prob):
    """1 km map of the probability that the 48-hour peak exceeds 250 ug/m3 (tier S, 32 members)."""
    ny, nx = prob.shape
    fig = new_figure(3.75, width_in=4.6)
    left, bottom, side = 0.60, 0.48, 3.12
    W, H = fig.get_size_inches()
    ax = fig.add_axes([left / W, bottom / H, side / W, side / H])
    cax = fig.add_axes([(left + side + 0.14) / W, bottom / H, 0.13 / W, side / H])
    im = ax.imshow(prob, origin="lower", extent=(0, nx, 0, ny), cmap=seq_cmap(), vmin=0,
                   vmax=1, interpolation="nearest", aspect="equal")
    for s in ax.spines.values():
        s.set_visible(True)
        s.set_color(COLORS["axis"])
        s.set_linewidth(0.8)
    ax.xaxis.set_major_locator(ticker.MultipleLocator(20))
    ax.yaxis.set_major_locator(ticker.MultipleLocator(20))
    ax.set_xlabel("East (km)")
    ax.set_ylabel("North (km)")
    cb = fig.colorbar(im, cax=cax, ticks=[0, 0.25, 0.5, 0.75, 1.0])
    cb.outline.set_visible(False)
    cb.ax.tick_params(length=0, pad=4)
    cb.ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    cb.set_label("Probability of 48-hour peak > 250 µg/m³", color=COLORS["ink2"],
                 fontsize=9.5, labelpad=7)
    return save(fig, "phase1/probmap_S.png")


def fig_flags(summary):
    """Time per part for each build on tier S, 32 members (Table 3.4)."""
    rows = [("S_n120_M32", "-O3 -march=native (official)"), ("S_n120_M32_O2", "-O2"),
            ("S_n120_M32_O0", "-O0"),
            ("S_n120_M32_fullproduct", "Official + hotspots + 1 km map")]
    fig = new_figure(2.75)
    set_margins(fig, left=1.95, right=0.25, top=0.40, bottom=0.48)
    ax = fig.add_subplot(111)
    ax.set_xlim(0, 16.5)
    n = len(rows)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_locator(ticker.MultipleLocator(2))
    ax.grid(axis="x")
    ax.set_xlabel("Time (s; fastest of 5 runs for each part)")
    lt = blended_transform_factory(ax.transAxes, ax.transData)
    for i, (lab, name) in enumerate(rows):
        r = summary[lab]
        vals = [r[f"{k}_min"] for k in PART_KEYS]
        # build name, and under it the stencil time (the part the flags change)
        ax.annotate(name, (0, i), xycoords=lt, xytext=(-8, 1.5), textcoords="offset points",
                    ha="right", va="bottom", fontsize=9.5, color=COLORS["ink"])
        ax.annotate(f"stencil {fmt(vals[0], 3)} s, {fmt(r['ns_per_update_min'], 3)} ns/update",
                    (0, i), xycoords=lt, xytext=(-8, -1.5), textcoords="offset points",
                    ha="right", va="top", fontsize=8.5, color=COLORS["ink2"])
        segs = stack_segments(ax, i, vals, PART_KEYS, height=0.58)
        k, x0, x1 = segs[1]
        text_in_bar(ax, x0, x1, i, fmt(vals[1], 2), COLORS[k])
        ax.annotate(f"{fmt(r['total_min'], 2)} s", (segs[-1][2], i), xytext=(4, 0),
                    textcoords="offset points", ha="left", va="center", fontsize=9,
                    color=COLORS["ink"])
    top_legend(fig, ax, [swatch(k) for k in PART_KEYS], LEGEND_PARTS)
    return save(fig, "phase1/flags.png")


def main():
    apply_style()
    summary, model, bw, agree = load_summary(), load_model(), load_bwbench(), load_agreement()
    prob = load_probmap()
    check_against_report(summary, model, bw, agree)
    paths = [
        fig_time_shares(model),
        fig_serial_product(model),
        fig_cost_per_update(summary, bw),
        fig_model_vs_measured(model),
        fig_amdahl(model),
        fig_tier_agreement(agree),
        fig_probmap(prob),
        fig_flags(summary),
    ]
    for p in paths:
        print("wrote", p)


if __name__ == "__main__":
    main()
