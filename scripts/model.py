#!/usr/bin/env python3
"""model.py -- the A1.4 work / memory model, its prediction error and the Amdahl bounds.

Usage:  python scripts/model.py      reads results/timings_summary.csv and results/bwbench.txt
                                      writes results/model.txt (readable) and results/model.json

The model (all costs are per unit of work, measured once and then reused):
  T = W_stencil * t_stencil(tier) + W_host * t_host + W_reduce * t_reduce + lines * t_line
  W_stencil = M * hours * steps_per_hour * n^2   (cell updates)
  W_host    = M * hours * n^2                    (emission evaluations, one per cell per hour)
  W_reduce  = M * hours * n^2                    (cells visited by the hourly statistics and peak)
  lines     = M * hours                          (output lines)
  t_stencil(tier) = max(t_compute, t_memory(tier))      (roofline-style)
     t_compute      = stencil time per update on tier S, where all three arrays sit in L2
     t_memory(tier) = time per element of the triad probe on arrays of the tier's size
t_compute, t_host, t_reduce and t_line are calibrated on tier S only; M, L and XL are
predictions, compared with the measured minimum. The steps per hour below are the
generator's values for the four tiers (smog_common.h make_grid(), as `smog_serial n M --info`
prints them).
"""
import csv
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
SPH = {120: 25, 480: 109, 1200: 320, 2400: 800}
TIER = {120: "S", 480: "M", 1200: "L", 2400: "XL"}
WINDOW = 3600.0                          # R1: 60 minutes


def pc(x):
    """A relative error as a percentage, without a minus sign on a rounded zero."""
    s = f"{100 * x:6.1f}%"
    return s.replace("-0.0%", " 0.0%")


def load_summary():
    with open(os.path.join(RES, "timings_summary.csv"), newline="") as f:
        return {r["label"]: r for r in csv.DictReader(f)}


def load_bw():
    bw = {}
    with open(os.path.join(RES, "bwbench.txt")) as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            t, n, N, mb, ns, g24, g32 = line.split()
            bw[t] = {"n": int(n), "mb": float(mb), "ns": float(ns), "gbs24": float(g24), "gbs32": float(g32)}
    return bw


def work(n, M, hours):
    return {"stencil": M * hours * SPH[n] * n * n, "host": M * hours * n * n,
            "reduce": M * hours * n * n, "lines": M * hours}


def g(r, k, stat="min"):
    return float(r[f"{k}_{stat}"])


def main():
    S = load_summary()
    bw = load_bw()
    base = S["S_n120_M32"]
    n0, M0, h0 = int(base["n"]), int(base["M"]), int(base["hours"])
    w0 = work(n0, M0, h0)
    cal = {"t_compute_ns": 1e9 * g(base, "stencil") / w0["stencil"],
           "t_host_ns": 1e9 * g(base, "host") / w0["host"],
           "t_reduce_ns": 1e9 * g(base, "reduce") / w0["reduce"],
           "t_line_us": 1e6 * g(base, "output") / w0["lines"],
           "t_init_ns_per_cell_member": 1e9 * g(base, "init") / (M0 * (n0 + 2) ** 2)}
    out = {"calibration_on_S": cal, "tiers": [], "amdahl": [], "feasibility": []}

    lines = ["MODEL CALIBRATED ON TIER S (n=120, 32 members)",
             f"  t_compute  {cal['t_compute_ns']:.3f} ns per cell update (in cache)",
             f"  t_host     {cal['t_host_ns']:.2f} ns per cell per hour (emission + ghosts)",
             f"  t_reduce   {cal['t_reduce_ns']:.2f} ns per cell per hour (statistics + peak)",
             f"  t_line     {cal['t_line_us']:.2f} us per output line", ""]

    # Model B adds one constant: the share eta of the probe's bandwidth that the
    # stencil reaches when its arrays live in main memory, calibrated on tier L.
    # Then t_stencil = max(t_compute, t_memory / eta). M and XL stay predictions.
    eta = None
    if "L_n1200_M1" in S:
        eta = bw["L"]["ns"] / g(S["L_n1200_M1"], "ns_per_update")
        cal["eta_from_L"] = eta
        lines.insert(5, f"  eta        {eta:.3f} share of probe bandwidth reached by the stencil (model B, from tier L)")

    for mname, use_eta in (("A", False), ("B", True)):
        if use_eta and eta is None:
            continue
        lines.append(f"MODEL {mname}: PREDICTION vs MEASUREMENT (minimum of the repetitions)"
                     + ("  [calibrated on S and L]" if use_eta else "  [calibrated on S only]"))
        lines.append(f"  {'run':18s} {'t_mem ns':>9s} {'t_sten pred':>11s} {'t_sten meas':>11s} "
                     f"{'err':>7s} {'T pred s':>10s} {'T meas s':>10s} {'err':>7s}")
        for label in ("S_n120_M32", "M_n480_M4", "L_n1200_M1", "XL_n2400_M1_4h", "XL_n2400_M1_48h"):
            if label not in S:
                continue
            r = S[label]
            n, M, h = int(r["n"]), int(r["M"]), int(r["hours"])
            w = work(n, M, h)
            tmem = bw[TIER[n]]["ns"]
            tst = max(cal["t_compute_ns"], tmem / eta if use_eta else tmem)
            meas_st = g(r, "ns_per_update")
            pred = (w["stencil"] * tst + w["host"] * cal["t_host_ns"] + w["reduce"] * cal["t_reduce_ns"]) * 1e-9 \
                + w["lines"] * cal["t_line_us"] * 1e-6 + cal["t_init_ns_per_cell_member"] * M * (n + 2) ** 2 * 1e-9
            meas = g(r, "total")
            e1, e2 = (tst - meas_st) / meas_st, (pred - meas) / meas
            out.setdefault("model_" + mname, []).append(
                {"label": label, "t_mem_ns": tmem, "t_stencil_pred_ns": tst, "t_stencil_meas_ns": meas_st,
                 "err_stencil": e1, "T_pred_s": pred, "T_meas_s": meas, "err_total": e2})
            lines.append(f"  {label:18s} {tmem:9.3f} {tst:11.3f} {meas_st:11.3f} {pc(e1)} "
                         f"{pred:10.2f} {meas:10.2f} {pc(e2)}")
        lines.append("")

    for label in ("S_n120_M32", "M_n480_M4", "L_n1200_M1", "XL_n2400_M1_4h", "XL_n2400_M1_48h"):
        if label not in S:
            continue
        r = S[label]
        n, M, h = int(r["n"]), int(r["M"]), int(r["hours"])
        w = work(n, M, h)
        tmem = bw[TIER[n]]["ns"]
        tst = max(cal["t_compute_ns"], tmem)
        meas_st = g(r, "ns_per_update")
        pred = (w["stencil"] * tst + w["host"] * cal["t_host_ns"] + w["reduce"] * cal["t_reduce_ns"]) * 1e-9 \
            + w["lines"] * cal["t_line_us"] * 1e-6 + cal["t_init_ns_per_cell_member"] * M * (n + 2) ** 2 * 1e-9
        meas = g(r, "total")
        e1 = (tst - meas_st) / meas_st
        e2 = (pred - meas) / meas
        out["tiers"].append({"label": label, "n": n, "M": M, "hours": h, "t_mem_ns": tmem,
                             "t_stencil_pred_ns": tst, "t_stencil_meas_ns": meas_st, "err_stencil": e1,
                             "T_pred_s": pred, "T_meas_s": meas, "err_total": e2,
                             "fractions": {k: g(r, k) / meas for k in ("init", "host", "stencil", "reduce", "output")}})
    lines.append("SHARE OF THE TIMED REGION (minimum run)")
    for t in out["tiers"]:
        lines.append(f"  {t['label']:18s} " + "  ".join(f"{k} {100 * v:5.1f}%" for k, v in t["fractions"].items()))
    lines.append("")

    # Amdahl bounds from each measured breakdown
    lines.append("AMDAHL BOUNDS  S(p) <= 1 / (f + (1 - f) / p)")
    lines.append("  A: only the stencil is parallel      (f = everything else)")
    lines.append("  B: stencil, host work and reductions parallel (f = output + init)")
    ps = (2, 4, 6, 12, 32)
    lines.append(f"  {'run':18s} {'case':4s} {'f':>8s} " + " ".join(f"{'p=' + str(p):>7s}" for p in ps) + f" {'p=inf':>7s}")
    for t in out["tiers"]:
        fr = t["fractions"]
        for case, f in (("A", 1 - fr["stencil"]), ("B", fr["output"] + fr["init"])):
            b = {p: 1 / (f + (1 - f) / p) for p in ps}
            out["amdahl"].append({"label": t["label"], "case": case, "f": f,
                                  "bounds": b, "limit": (1 / f if f > 0 else math.inf)})
            lines.append(f"  {t['label']:18s} {case:4s} {f:8.4f} " + " ".join(f"{b[p]:7.2f}" for p in ps)
                         + f" {1 / f:7.1f}")
    lines.append("")

    # Feasibility of the full product (48 h) against the 60-minute window, serial
    lines.append("SERIAL TIME OF THE FULL 48-HOUR PRODUCT (model, this laptop) AND SPEEDUP NEEDED FOR R1")
    lines.append(f"  {'tier':4s} {'members':>7s} {'serial s':>10s} {'serial h':>9s}  {'against the 60-minute window'}")
    for n in (120, 480, 1200, 2400):
        tst = max(cal["t_compute_ns"], bw[TIER[n]]["ns"])
        # use the measured per-update cost where we have it (better than the model)
        for t in out["tiers"]:
            if t["n"] == n:
                tst = t["t_stencil_meas_ns"]
        for M in (1, 16, 32):
            w = work(n, M, 48)
            T = (w["stencil"] * tst + w["host"] * cal["t_host_ns"] + w["reduce"] * cal["t_reduce_ns"]) * 1e-9 \
                + w["lines"] * cal["t_line_us"] * 1e-6
            out["feasibility"].append({"tier": TIER[n], "n": n, "M": M, "serial_s": T, "speedup_needed": T / WINDOW})
            verdict = (f"fits serially ({100 * T / WINDOW:.1f}% of the window)" if T <= WINDOW
                       else f"needs a speedup of {T / WINDOW:.2f}x")
            lines.append(f"  {TIER[n]:4s} {M:7d} {T:10.1f} {T / 3600:9.2f}  {verdict}")
    lines.append("")
    lines.append("MEMORY PROBE (triad, one core): " + ", ".join(
        f"{k} {v['mb']:.1f} MB -> {v['ns']:.3f} ns/elem ({v['gbs32']:.1f} GB/s counting 32 B)" for k, v in bw.items()))

    text = "\n".join(lines) + "\n"
    with open(os.path.join(RES, "model.txt"), "w") as f:
        f.write(text)
    with open(os.path.join(RES, "model.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(text)


if __name__ == "__main__":
    main()
