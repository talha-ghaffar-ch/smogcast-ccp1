"""figures_phase3.py -- draw the figures of the Phase 3 documents (final report, decision
memo, advisory brief).

    python scripts/figures_phase3.py          (needs matplotlib and numpy)

Reads results/phase3/, uses the style of figures_phase1.py and writes into docs/figures/phase3/.
"""
import csv

import numpy as np

from figures_phase1 import (COLORS, ROOT, apply_style, new_figure, plt, save, seq_cmap,
                            set_margins, stack_segments, swatch, top_legend)

P3 = ROOT / "results" / "phase3"
TIER = {120: "S", 480: "M", 1200: "L", 2400: "XL"}
NAMES = ["South-West", "South", "South-East", "West", "Centre", "East", "North-West", "North", "North-East"]


def table(name):
    with open(P3 / name, newline="") as f:
        return [{k: v if k in ("version", "options") else float(v) for k, v in r.items()}
                for r in csv.DictReader(f)]


def fig_before_after():
    """Time breakdown before and after, as a share of the time before."""
    rows = table("compare.csv")
    COLORS["halo"] = COLORS["cmp2"]
    parts = ["stencil", "halo", "host", "reduce", "output"]
    fig = new_figure(3.5)
    axes = fig.subplots(1, 3, sharey=True)
    set_margins(fig, 0.75, 0.12, 0.72, 0.42, wspace=0.12)
    for ax, version, title in zip(axes, ("omp", "mpi", "cuda"),
                                  ("OpenMP: cache blocking", "MPI: halo overlap", "CUDA: keep the source fields")):
        for t, n in enumerate((120, 480, 1200, 2400)):
            pair = [next(r for r in rows if r["version"] == v and r["n"] == n) for v in (version, version + "+")]
            for k, r in enumerate(pair):
                share = [100 * x / pair[0]["total"] for x in
                         (r["stencil"], r["halo"], r["host"], r["reduce"], r["output"] + r["init"])]
                y = 3 * t + k
                stack_segments(ax, y, share, parts, 0.78)
                label = f"{r['total']:.1f} s" + (f", {pair[0]['total'] / r['total']:.1f}×" if k else "")
                ax.text(sum(share) + 2, y, label, va="center", fontsize=8, color=COLORS["ink"])
        ax.set_title(title, fontsize=9.5, color=COLORS["ink"], loc="left", pad=5)
        ax.set_xlim(0, 135)
        ax.set_xticks([0, 50, 100])
        ax.set_xlabel("% of the time before")
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0)
    axes[0].set_yticks([3 * t + k for t in range(4) for k in (0, 1)],
                       [f"{t} {w}" for t in "S M L XL".split() for w in ("before", "after")])
    axes[0].invert_yaxis()
    top_legend(fig, axes[0], [swatch(p) for p in parts],
               ["time steps", "halo exchange", "source field", "statistics", "output and set-up"], y_pad_in=0.32)
    save(fig, "phase3/before_after.png")


def fig_scaling():
    """Left: strong scaling on tier L. Right: weak scaling, 1200 x 1200 cells per worker."""
    series = [("omp", "OpenMP before", "cmp1", "o"), ("omp+", "OpenMP, cache blocking", "cmp2", "s"),
              ("mpi", "MPI", "cmp3", "^")]
    fig = new_figure(3.0)
    a, b = fig.subplots(1, 2)
    set_margins(fig, 0.55, 0.15, 0.55, 0.48, wspace=0.25)
    strong, weak = table("strong.csv"), table("weak.csv")
    base = next(r for r in strong if r["version"] == "omp" and r["workers"] == 1)["total"]
    handles = []
    for version, label, color, mark in series:
        s = [(r["workers"], base / r["total"]) for r in strong if r["version"] == version]
        h, = a.plot(*zip(*s), marker=mark, ms=5, color=COLORS[color])
        handles.append((h, label))
        w = [(r["workers"], r["stencil"] + r["halo"], r["n"]) for r in weak if r["version"] == version]
        per_step = [(p, 1e3 * t / steps_per_hour(n)) for p, t, n in w]
        b.plot(*zip(*per_step), marker=mark, ms=5, color=COLORS[color])
        b.annotate(f"{per_step[-1][1]:.1f}", (6, per_step[-1][1]), xytext=(5, 0), textcoords="offset points",
                   va="center", fontsize=8.5)
        a.annotate(f"{max(x[1] for x in s if x[0] == 6):.1f}×", (6, next(x[1] for x in s if x[0] == 6)),
                   xytext=(0, 6), textcoords="offset points", ha="center", fontsize=8.5)
    a.plot([1, 6], [1, 6], ls="--", lw=1, color=COLORS["ink2"])
    a.text(4.2, 4.6, "ideal", color=COLORS["ink2"], fontsize=8.5, ha="right")
    a.set(xlim=(0, 12.5), ylim=(0, 6.5), xticks=[1, 2, 4, 6, 12], xlabel="threads or processes",
          title="Strong scaling: speedup on tier L")
    b.set(xlim=(0.5, 6.8), ylim=(0, None), xticks=[1, 2, 4, 6], xlabel="threads or processes",
          title="Weak scaling: ms per time step (ideal: flat)")
    for ax in (a, b):
        ax.title.set_fontsize(9.5)
        ax.title.set_color(COLORS["ink"])
        ax.grid(axis="y")
    top_legend(fig, a, [h for h, _ in handles], [l for _, l in handles], y_pad_in=0.28)
    save(fig, "phase3/scaling.png")


def steps_per_hour(n):
    """The generator's stability rule (make_grid in kit/smog_common.h)."""
    dx = 120000 / n
    return int(np.ceil(3600 / (0.9 / (6 / dx + 200 / dx ** 2)) - 1e-9))


def fig_map():
    """The 1 km exceedance-probability map of the recommended forecast (R5)."""
    prob = 100 * np.loadtxt(P3 / "product" / "forecast_map.csv", delimiter=",")
    fig = new_figure(3.6, 4.3)
    ax = fig.add_axes([0.13, 0.12, 0.69, 0.85])
    im = ax.imshow(prob, origin="lower", extent=(0, 120, 0, 120), cmap=seq_cmap(), vmin=0, vmax=100)
    for k in (40, 80):
        ax.axhline(k, color="white", lw=1)
        ax.axvline(k, color="white", lw=1)
    for d, name in enumerate(NAMES):
        ax.text(40 * (d % 3) + 2, 40 * (d // 3) + 37, name, fontsize=7.5, va="top", color=COLORS["ink"],
                bbox=dict(facecolor="white", alpha=0.8, pad=1.2, lw=0))
    ax.set(xlabel="km from the western edge", ylabel="km from the southern edge",
           xticks=range(0, 121, 40), yticks=range(0, 121, 40))
    bar = fig.colorbar(im, ax=ax, fraction=0.045, pad=0.03)
    bar.set_label("chance of exceeding 250 µg/m³ (%)")
    bar.outline.set_visible(False)
    save(fig, "phase3/map.png")


if __name__ == "__main__":
    apply_style()
    fig_before_after()
    fig_scaling()
    fig_map()
    plt.close("all")
