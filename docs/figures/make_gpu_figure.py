"""Roofline of the RTX 5060 Ti 16 GB for the SmogCast stencil (double precision).

Draws fig_gpu_roofline.png for Section 2.4.3 of the Phase 1 report. The numbers are
published card specifications and the stated planning assumptions of that section,
not measurements (the card is measured in Phase 2).

    python make_gpu_figure.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_figures import COLORS, apply_style, new_figure, save, set_margins  # noqa: E402
from matplotlib import ticker  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

PEAK_BW = 448.0          # GB/s, 128-bit GDDR7 at 28 Gbps
PEAK_FP64 = 370.4        # GFLOP/s, 36 SMs x 2 FP64 per clock x 2 (FMA) x 2.572 GHz
PLAN_BW = 0.85 * PEAK_BW  # 381 GB/s, assumed sustained
MIX_FP64 = 262.3         # GFLOP/s, 17 operations in 12 instructions (5 FMAs)
B5090_BW, B5090_FP64 = 1792.0, 1637.0
FLOPS = 17.0
POINTS = [(FLOPS / 32.0, "32 B per update"), (FLOPS / 24.0, "24 B per update")]


def roof(x, bw, peak):
    return np.minimum(bw * x, peak)


def main():
    apply_style()
    fig = new_figure(3.3)
    set_margins(fig, left=0.72, right=0.18, top=0.42, bottom=0.5)
    ax = fig.add_subplot(111)
    x = np.logspace(np.log10(0.08), np.log10(8.0), 400)

    ax.plot(x, roof(x, B5090_BW, B5090_FP64), color=COLORS["axis"], lw=1.3, ls="-")
    ax.plot(x, roof(x, PEAK_BW, PEAK_FP64), color=COLORS["XL"], lw=1.8)
    ax.plot(x, roof(x, PLAN_BW, MIX_FP64), color=COLORS["M"], lw=1.6, ls=(0, (4, 2)))

    for xi, label in POINTS:
        yi = roof(xi, PLAN_BW, MIX_FP64)
        ax.plot([xi], [yi], "o", ms=6.5, color=COLORS["stencil"], mec="white", mew=0.8, zorder=5)
        ax.annotate(f"Stencil, {label}\n{xi:.2f} FLOP/byte, {yi:.0f} GFLOP/s", (xi, yi),
                    xytext=(-8, 12) if xi < 0.6 else (10, -34), textcoords="offset points",
                    ha="right" if xi < 0.6 else "left", fontsize=8.5, color=COLORS["ink"])

    for xr, yr, txt, ha in ((PEAK_FP64 / PEAK_BW, PEAK_FP64, " ridge 0.83", "left"),
                            (MIX_FP64 / PLAN_BW, MIX_FP64, "ridge 0.69 ", "right")):
        ax.plot([xr, xr], [20, yr], color=COLORS["ink2"], lw=0.8, ls=(0, (2, 2)))
        ax.text(xr, 22, txt, fontsize=8, color=COLORS["ink2"], ha=ha, va="bottom")

    ax.text(5.5, PEAK_FP64 * 1.07, "FP64 peak 370 GFLOP/s", fontsize=8.5, color=COLORS["XL"],
            ha="right", va="bottom")
    ax.text(5.5, MIX_FP64 * 1.04, "FP64 for our FMA mix 262 GFLOP/s", fontsize=8,
            color=COLORS["M"], ha="right", va="bottom")
    ax.text(5.5, B5090_FP64 * 1.07, "RTX 5090 FP64 peak 1,637 GFLOP/s", fontsize=8.5,
            color=COLORS["ink2"], ha="right", va="bottom")

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(0.08, 8.0)
    ax.set_ylim(20, 3500)
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.grid(True, which="major", axis="both")
    ax.set_xlabel("Arithmetic intensity (FP64 operations per byte of GPU memory traffic)")
    ax.set_ylabel("Attainable FP64 rate (GFLOP/s)")

    handles = [Line2D([], [], color=COLORS["XL"], lw=1.8),
               Line2D([], [], color=COLORS["M"], lw=1.6, ls=(0, (4, 2))),
               Line2D([], [], color=COLORS["axis"], lw=1.3)]
    labels = ["RTX 5060 Ti peak", "RTX 5060 Ti planning roof (85% of bandwidth)", "RTX 5090 peak (first plan)"]
    pos = ax.get_position()
    fig.legend(handles, labels, loc="lower left", ncol=3, bbox_to_anchor=(pos.x0, pos.y1 + 0.03),
               bbox_transform=fig.transFigure)
    save(fig, "fig_gpu_roofline.png")


if __name__ == "__main__":
    main()
