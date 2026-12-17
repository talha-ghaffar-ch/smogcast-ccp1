# SmogCast (CCP-1): 48-hour PM2.5 forecast for Lahore

CC425 Parallel and Distributed Computing, Fall 2026, Complex Computing Problem 1.

The program forecasts PM2.5 smog over a 120 km x 120 km region around Lahore for
48 hours, for an ensemble of up to 32 wind scenarios. Each member updates every
grid cell from its four neighbours (a 5-point stencil with upwind advection,
diffusion, decay and emissions), and after every simulated hour it reduces the
field to district means and maxima, population-weighted exposure, threshold
counts and the top-20 hotspots. The semester takes it from a verified serial
baseline (Phase 1, this version) to OpenMP, MPI and CUDA.

## Team

| Name | Registration | GitHub |
|---|---|---|
| Talha Ghaffar | F2023266045 | @talha-ghaffar-ch |
| Filzah Khan Niazi | F2023266840 | @filzahniazi26 |
| Syeda Maria Rizvi | F2023266027 | @syedamariarizvi |

## Phase 1 status

- The serial baseline passes the instructor's reference test (`kit/compare.py`)
  on tier S (32 members) and tier M (4 members), with four different builds
  (`-O3 -march=native`, the same with fused multiply-add, `-O2`, `-O0`).
  See `results/verify/summary.txt`.
- A deliberately wrong in-place (single-grid) update fails the same test. This is
  our evidence that the stencil needs two grids.
- Tiers L and XL have no reference file; there we check that a build that
  fuses multiply-adds and a build that does not (different rounding) agree to
  the same 1e-9 tolerance (`results/selfcheck/`).
- Timings, profile, bandwidth probe and the performance model are in `results/`.
  The written analysis (A1.1 to A1.4) is the Word report in `docs/`.

## Repository layout

```
kit/                 instructor's Phase 1 kit v1.1, unchanged (generator header,
                     compare.py, reference outputs for tiers S and M)
src/smog_serial.c    serial baseline: time loop, stencil, double buffering,
                     48-hour peak, exceedance map, timers, optional R5 outputs
tools/bwbench.c      single-core memory-bandwidth probe used by the model
scripts/verify.py    reference test (the A1.3 gate) for all builds
scripts/bench.py     repeated timing runs (warm-up + 5 repetitions, min/median/max)
scripts/model.py     work/memory model, prediction error, Amdahl bounds
scripts/platform_info.py   records the machine and compiler
scripts/run_phase1.py      runs everything above in order
results/             every number in the report, with the raw timing CSV
docs/                Phase 1 report and the contribution log (Word)
Makefile             builds every binary
```

## Build

You need GCC and make. On Windows we use the MSYS2 UCRT64 toolchain
(`pacman -S mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-make`), with
`C:\msys64\ucrt64\bin` on the PATH. On Linux any GCC works.

```
mingw32-make all pg      # Windows
make all pg              # Linux
```

This builds `smog_serial` (official build, `-O3 -march=native`),
`smog_serial_fma` (same, with fused multiply-add), `smog_serial_O2`,
`smog_serial_O0`, `smog_serial_pg` (gprof) and `bwbench`.

## Run

```
smog_serial n M out.txt [--hours H] [--hotspots FILE] [--probmap FILE] [--inplace] [--info]
```

| Tier | n | Command |
|---|---|---|
| S | 120 | `smog_serial 120 32 mine_S.txt` |
| M | 480 | `smog_serial 480 4 mine_M.txt` |
| L | 1200 | `smog_serial 1200 1 mine_L.txt` |
| XL | 2400 | `smog_serial 2400 1 mine_XL.txt` (about 10 minutes per member here) |

Check a result against the reference:

```
python kit/compare.py kit/reference/ref_S_n120_M32.txt mine_S.txt
```

Every run prints one `TIMING` line to stderr: the total of the fixed timed
region and its parts (member set-up, hourly host work, stencil, reductions,
output), the cost per cell update, the timer's resolution and the build flags.

## Reproduce every Phase 1 result

```
python scripts/run_phase1.py
```

or one step at a time: `platform`, `verify`, `bandwidth`, `bench`, `profile`,
`selfcheck`, `xl48`, `model`. It takes about 35 minutes on our laptop.

## How we work together

1. Clone, then set your own identity so the commits are yours:
   `git config user.name "Your Name"` and `git config user.email "<your GitHub email or noreply address>"`.
2. Work on a branch: `git switch -c yourname/topic`.
3. Before pushing a change to the solver, run `python scripts/verify.py`; it
   must end with `ALL EXPECTED RESULTS HOLD`.
4. Push the branch and open a pull request; another member reviews it before
   it is merged into `main`.
5. Add your own entry to the contribution log in `docs/` each week.

Rules: never edit `kit/`; only the instructor's synthetic data goes into this
repository; report every timing with the machine it ran on, including results
that went against our predictions.

## Sources

- `kit/` is the instructor's SmogCast Phase 1 kit v1.1 (13 Dec 2026), used
  unchanged as the specification requires.
- Everything else in this repository was written by the team.
