# SmogCast (CCP-1): 48-hour PM2.5 forecast for Lahore

CC425 Parallel and Distributed Computing, Fall 2026, Complex Computing Problem 1.

SmogCast forecasts PM2.5 smog over a 120 km x 120 km region around Lahore for
the next 48 hours, for an ensemble of up to 32 wind scenarios (members). Each
member advances every grid cell from its four neighbours (a 5-point stencil
with upwind advection, diffusion, decay and emissions) and, after every
simulated hour, reduces the field to district means and maxima,
population-weighted exposure, threshold counts and the top-20 hotspots. The
forecast must be ready within 60 minutes so that the air-quality cell can issue
its public advisory, including whether schools should close.

Over the semester we take this computation from a verified serial baseline
(Phase 1) to OpenMP, MPI and CUDA versions (Phase 2), and then to an optimised
configuration we can defend (Phase 3).

## Team

| Name | Registration | GitHub |
|---|---|---|
| Talha Ghaffar | F2023266045 | [@talha-ghaffar-ch](https://github.com/talha-ghaffar-ch) |
| Filzah Khan Niazi | F2023266840 | [@filzahniazi26](https://github.com/filzahniazi26) |
| Syeda Maria Rizvi | F2023266027 | [@syedamariarizvi](https://github.com/syedamariarizvi) |

## Status

| Phase | What it delivers | State |
|---|---|---|
| 1. Analyze and baseline | Problem formulation, dependence analysis and parallel designs, verified serial baseline with its measurement method, profile and performance model (A1.1 to A1.4) | Complete. The baseline passes the instructor's reference test |
| 2. Construct and verify | OpenMP, MPI and CUDA versions, verification suite, reproducible builds | Next. The GPU set-up for our RTX 5060 Ti 16 GB is ready in `cuda/` (see below) |
| 3. Optimize, decide and defend | Bottleneck diagnosis, optimisation study, decision memo, final report | Later |

**Phase 1 report:** [`docs/SmogCast_Phase1_Report.pdf`](docs/SmogCast_Phase1_Report.pdf) (to read on GitHub) and
[`docs/SmogCast_Phase1_Report.docx`](docs/SmogCast_Phase1_Report.docx) (the Word original).
**Contribution log:** [`docs/SmogCast_Contribution_Log.docx`](docs/SmogCast_Contribution_Log.docx).

## Phase 1 results at a glance

All timings come from one core of our development laptop: an HP ProBook 650 G4
with an Intel Core i7-8850H (6 cores, 12 threads) and 23.3 GB RAM, running
Windows 11 and GCC 16.2.0 with `-O3 -march=native`. Each is the minimum of 5
runs after a warm-up. [`results/platform.txt`](results/platform.txt) has the
full platform record.

**Reference test (the Phase 1 gate).** We ran `kit/compare.py` against the
instructor's reference outputs, with a relative tolerance of 1e-9:

| Build | Tier S, 32 members | Tier M, 4 members |
|---|---|---|
| `-O3 -march=native` (official) | PASS, worst relative error 6.7e-13 | PASS, identical to the reference |
| the same with fused multiply-add | PASS, 9.5e-13 | PASS, 4.6e-13 |
| `-O2` | PASS, 6.7e-13 | PASS, identical |
| `-O0` | PASS, 6.7e-13 | PASS, identical |
| deliberately wrong in-place update (`--inplace`) | FAIL, as expected, with errors from hour 1 | not run |

Tiers L and XL have no reference file. For those, two builds that round
differently (with and without fused multiply-add) agree within the same
tolerance. L is checked over all 48 hours and XL over the first 4 hours
([`results/selfcheck/`](results/selfcheck/)).

**Serial timings.**

| Run | Total (s) | Stencil cost (ns per cell update) |
|---|---|---|
| S (120 x 120, 1 km), 32 members, 48 h | 6.39 | 1.22 |
| M (480 x 480, 250 m), 4 members, 48 h | 18.63 | 1.49 |
| L (1200 x 1200, 100 m), 1 member, 48 h | 56.96 | 1.78 |
| XL (2400 x 2400, 50 m), 1 member, 48 h (single run) | 509.13 | 1.98 |

**What we learned.**

- On the small tiers, the hourly emission field takes most of the time, not
  the stencil: 79% of tier S and 55% of tier M. Parallelising only the stencil
  could never make tier S more than 1.1 times faster (Amdahl's law).
- Our work and memory model predicts the serial time of every tier within
  about 8% ([`results/model.txt`](results/model.txt)).
- One core already fits L (100 m) with 32 members inside the 60-minute window
  (about 30 minutes). XL (50 m) with 32 members would take about 4.5 hours.
  That needs roughly 5 times more speed, which points to the GPU.

## Repository layout

```
kit/                         instructor's Phase 1 kit v1.1, unchanged:
  smog_common.h              generator header (parameters, inputs, statistics)
  smog_inputs.c              writes the generator's input fields as CSV
  compare.py                 the reference test
  reference/                 reference outputs for tiers S and M
src/smog_serial.c            serial baseline: time loop, stencil with double
                             buffering, 48-hour peak, exceedance map, timers
tools/bwbench.c              single-core memory-bandwidth probe used by the model
cuda/check_env.ps1           checks a Windows PC for Phase 2 GPU work
cuda/build.ps1               builds (and runs) the GPU smoke test with nvcc
cuda/CMakeLists.txt          the same build with CMake
cuda/smoke_test.cu           GPU smoke test: device, bandwidth, launch cost, PCIe
scripts/verify.py            reference test (the Phase 1 gate) for every build
scripts/bench.py             timing runs: warm-up, then repetitions (min/median/max)
scripts/model.py             work and memory model, prediction error, Amdahl bounds
scripts/tier_agreement.py    do two grid resolutions give the same district decisions?
scripts/platform_info.py     records the machine and the compiler
scripts/run_phase1.py        runs every Phase 1 step in order
results/                     every number in the report (guide below)
docs/                        Phase 1 report (Word and PDF) and contribution log
docs/figures/                the report's figures and the scripts that draw them
Makefile                     builds every binary
```

## Requirements

| Tool | Version we used | Needed for |
|---|---|---|
| GCC (C11) | 16.2.0, MSYS2 UCRT64 | building the solver and the probe |
| GNU Make | 4.4.1 (`mingw32-make` on Windows) | `make all pg` |
| Python 3 | 3.12.10, standard library only | `compare.py` and every script |
| gprof | from binutils, installed with GCC | the `profile` step only |
| matplotlib, numpy | 3.11.2, 2.5.5 | redrawing the report's figures only |

On Windows we installed MSYS2 and then ran
`pacman -S mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-make`, with
`C:\msys64\ucrt64\bin` on the PATH. If typing `python` on Windows opens the
Microsoft Store, turn off the `python.exe` and `python3.exe` entries under
Settings > Apps > Advanced app settings > App execution aliases. On Linux any
recent GCC works, and the commands below use `make`, `./smog_serial` and
`python3` instead.

## Build

```
mingw32-make all pg      # Windows
make all pg              # Linux
```

| Binary | Flags | Used for |
|---|---|---|
| `smog_serial` | `-O3 -march=native` | the official baseline |
| `smog_serial_fma` | the same plus `-ffp-contract=fast` | a build that rounds differently, for the L and XL cross-check |
| `smog_serial_O2`, `smog_serial_O0` | `-O2`, `-O0` | the effect of compiler flags |
| `smog_serial_pg` | `-O2 -pg -fno-inline` | the gprof profile |
| `bwbench` | `-O3 -march=native` | the memory-bandwidth probe |

All of them compile without warnings under `-Wall -Wextra`.
`mingw32-make clean` (or `make clean`) removes them again.

## Run

```
smog_serial n M out.txt [--hours H] [--hotspots FILE] [--probmap FILE] [--inplace]
smog_serial n M --info
```

| Tier | Grid | Command on Windows (PowerShell) |
|---|---|---|
| S | 120 x 120 (1 km) | `.\smog_serial.exe 120 32 mine_S.txt` |
| M | 480 x 480 (250 m) | `.\smog_serial.exe 480 4 mine_M.txt` |
| L | 1200 x 1200 (100 m) | `.\smog_serial.exe 1200 1 mine_L.txt` |
| XL | 2400 x 2400 (50 m) | `.\smog_serial.exe 2400 1 mine_XL.txt` (about 8.5 minutes per member on our laptop) |

| Option | Meaning |
|---|---|
| `--hours H` | simulate only the first H hours (used to time the big tiers quickly) |
| `--hotspots FILE` | also write the top-20 hotspot cells of every member and hour |
| `--probmap FILE` | also write the 1 km exceedance-probability map as CSV |
| `--inplace` | a deliberately wrong single-grid update, kept as evidence for the dependence analysis |
| `--info` | print the grid, the time step and the work for n and M, then exit |

Every run prints one `TIMING` line to stderr. It gives the total of the fixed
timed region and its parts (member set-up, hourly host work, stencil,
reductions, output), the cost per cell update, the timer's resolution and the
build flags.

To check an output file against the instructor's reference:

```
python kit/compare.py kit/reference/ref_S_n120_M32.txt mine_S.txt
python kit/compare.py kit/reference/ref_M_n480_M4.txt mine_M.txt
```

## Reproduce every Phase 1 result

```
python scripts/verify.py          # reference test for every build, about 3.5 minutes
python scripts/run_phase1.py      # every step, about 32 minutes on our laptop
```

`verify.py` must end with `ALL EXPECTED RESULTS HOLD`. You can also give
`run_phase1.py` single steps. In order they are `platform`, `verify`,
`bandwidth`, `bench`, `profile`, `selfcheck`, `xl48`, `model` and `agreement`
(for example `python scripts/run_phase1.py bench model`). Running the scripts
on another computer replaces the numbers in `results/` with that computer's,
so commit them with a message that names the machine.

**What is in `results/`:**

| File | Contents |
|---|---|
| `platform.txt` | machine, operating system, compiler and power settings of the timing runs |
| `verify/summary.txt`, `verify/*.log` | reference-test result for every build, with compare.py's full report |
| `selfcheck/compare_L.log`, `compare_XL.log` | the L and XL cross-check between two builds |
| `timings_raw.csv`, `timings_summary.csv` | every timed run, and the min/median/max per configuration |
| `bwbench.txt` | memory bandwidth on one core for arrays the size of each tier |
| `profile/gprof_S.txt`, `gprof_M.txt` | gprof flat profiles of tiers S and M |
| `model.txt`, `model.json` | the performance model, its errors, the Amdahl bounds and the serial time of every tier and ensemble size |
| `tier_agreement_*.txt` | how often two tiers lead to the same district decisions |
| `hotspots_S.txt`, `probmap_S.csv` | the R5 extras for tier S: top-20 hotspots per member and hour, and the 1 km exceedance-probability map |
| `gpu/smoke_<computer>.txt` | GPU smoke-test results, written on the home PC by `cuda\build.ps1 -Run` |

The report's figures are drawn from these files by
`python docs/figures/make_figures.py` and `python docs/figures/make_gpu_figure.py`.

## Phase 2 GPU set-up on the home PC (RTX 5060 Ti 16 GB)

Phase 2's CUDA version will run on an NVIDIA GeForce RTX 5060 Ti 16 GB
(Blackwell, compute capability 12.0, so the compiler target is `sm_120`). The
files in `cuda/` prepare that PC. They do not contain SmogCast code yet. They
check the toolchain and measure the GPU numbers that the Phase 1 model could
only assume (memory bandwidth, launch cost, PCIe copy speed). We wrote them on
the laptop, which has no NVIDIA GPU, so their first build happens on the home
PC.

Install in this order:

1. The latest NVIDIA driver from nvidia.com/drivers. Since CUDA 13.1 the
   driver is no longer bundled with the toolkit.
2. Visual Studio 2022 (17.x) or 2026 (18.x) Build Tools with the
   "Desktop development with C++" workload, for the MSVC host compiler.
3. CUDA Toolkit 13.5. Any version from 12.8 on supports `sm_120`.
4. CMake, only if you want the CMake build. The `build.ps1` route does not
   need it.

Then, from the repository root:

```
powershell -ExecutionPolicy Bypass -File cuda\check_env.ps1
powershell -ExecutionPolicy Bypass -File cuda\build.ps1 -Run
```

`check_env.ps1` checks the GPU, the driver, the compute capability, the PCIe
link, nvcc, MSVC, CMake, Python and Git. It prints PASS, WARN or FAIL for each,
with the fix for anything missing. `build.ps1` builds
`cuda\build\gpu_smoke.exe` with `nvcc -O3 -arch=sm_120`; with `-Run` it also
runs the test and writes `results\gpu\smoke_<computer>.txt`. Exit code 0
means every check passed. The CMake alternative is:

```
cmake -S cuda -B cuda\build
cmake --build cuda\build --config Release
mkdir results\gpu
cuda\build\Release\gpu_smoke.exe results\gpu\smoke_$env:COMPUTERNAME.txt
```

The install order is also written at the top of `cuda/check_env.ps1`. Section 2.4.3
of the report has the CUDA design, and Section 4.7 the predictions these
measurements will test.

## How we work together

1. Clone the repository and set your own identity so that your commits are
   yours: `git config user.name "Your Name"` and
   `git config user.email "<your GitHub email or noreply address>"`.
2. Work on a branch: `git switch -c yourname/topic`.
3. Before you push a change to the solver, run `python scripts/verify.py`. It
   must end with `ALL EXPECTED RESULTS HOLD`. The logs in `results/verify/`
   record each run's timing, so they change on every run. Use
   `git restore results/verify` unless you mean to update them.
4. Push the branch and open a pull request. Another member reviews it before
   it is merged into `main`.
5. Add your own entry to the contribution log in `docs/` each week.

Our rules: `kit/` is never edited. Only the instructor's synthetic data goes
into this repository. Every timing is reported with the machine it ran on,
including results that go against our predictions.

## Sources and use

- `kit/` is the instructor's SmogCast Phase 1 kit v1.1 (13 December 2026). We
  use it unchanged, as the specification requires, and it belongs to the
  course.
- Everything else in this repository was written by the team listed above as
  coursework for CC425 at UMT.
