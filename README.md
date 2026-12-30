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
| 1. Analyze and baseline | Problem formulation, dependence analysis and parallel designs, verified serial baseline, profile and performance model (A1.1 to A1.4) | Complete |
| 2. Construct and verify | OpenMP, MPI and CUDA versions, verification suite, reproducible builds (A2.1 to A2.3) | Complete |
| 3. Optimize, decide and defend | Bottleneck diagnosis, optimisation study, decision memo, advisory brief, final report (A3.1 to A3.4a) | Complete |

**Reports:** [Phase 1](docs/SmogCast_Phase1_Report.pdf), [Phase 2](docs/SmogCast_Phase2_Report.pdf) and
[final report](docs/SmogCast_Final_Report.pdf), with the [decision memo](docs/SmogCast_Decision_Memo.pdf) and the
[advisory brief](docs/SmogCast_Advisory_Brief.pdf) (the Word originals are beside them in `docs/`).
**Contribution log:** [`docs/SmogCast_Contribution_Log.docx`](docs/SmogCast_Contribution_Log.docx).

## Phase 3: optimisations, measurements and the final forecast

With the same tools installed, open PowerShell in the repository root:

```
mingw32-make phase3
```

It builds everything, repeats the tests with the optimisations switched on, takes all
measurements, runs the complete 48-hour forecasts and derives the district advice.
Everything goes to `results/phase3/`. Leave the PC alone meanwhile, because other
programs disturb the timings. It takes about 70 minutes on our PC.

Each optimisation is a switch, so the Phase 2 version is the same program without it:

| Version | Switch | What it does |
|---|---|---|
| OpenMP | `--block 6` | cache blocking: six time steps on a small block of rows before moving on |
| MPI | `--overlap 1` | update the inner rows while the halo messages travel |
| CUDA | `--keepsource 1` | compute the 48 hourly source fields once and keep them on the GPU |

The recommended forecast (100 m cells, 32 members, with every output file):

```
.\smog_cuda.exe 1200 32 forecast.txt --keepsource 1 --hotspots hotspots.txt --probmap map.csv
```

### Where each Phase 3 result comes from

Each step can also run alone, for example `python scripts/run_phase3.py weak`.

| File in `results/phase3/` | Contents | Made by |
|---|---|---|
| `platform.txt` | the PC, compiler versions and driver | `python scripts/run_phase3.py` |
| `test_matrix.csv`, `determinism.txt`, `gpu_tools.txt`, `test_summary.txt` | the Phase 2 tests with the switches on | `python tests/run_tests.py optimized` |
| `probe.csv` | memory speed and barrier cost of the PC | `run_phase3.py probe` |
| `compare.csv` | each version before and after its optimisation | `run_phase3.py compare` |
| `gpulimit.csv` | GPU time steps with and without fused multiply-add | `run_phase3.py gpulimit` |
| `blocksize.csv` | cache blocking with 1 to 12 steps per block | `run_phase3.py blocksize` |
| `strong.csv`, `weak.csv` | strong and weak scaling | `run_phase3.py strong weak` |
| `members.csv` | CUDA with 1 to 32 members | `run_phase3.py members` |
| `quicklook.csv` | the 1 km run with every version | `run_phase3.py quicklook` |
| `product.csv` | times of the complete 48-hour forecasts | `run_phase3.py product` |
| `product/` | the recommended forecast: hourly statistics, hotspots, 1 km map | `run_phase3.py product` |
| `districts.csv`, `advisory.txt`, `hotspot_areas.csv`, `tier_agreement.txt` | advice per district, where the hotspots lie, comparison with other grids | `python scripts/advisory.py` |
| `full_check.txt` | the complete GPU and OpenMP forecasts against the serial program | `python scripts/advisory.py` |

The files ending in `_raw.csv` hold every single run. `python docs/figures/make_phase3_figures.py`
(needs matplotlib) draws the figures.

### Phase 3 results at a glance

- **Recommended forecast:** 100 m cells, 32 members, CUDA: 86 s for the complete 48 hours
  (slowest of 5 runs). Without the GPU, OpenMP needs 3.5 min.
- **50 m cells, 32 members, CUDA:** 12.9 min.
- **Tests with the optimisations on:** 67 of 67 pass.
- **What limited the speed:** OpenMP waited at barriers on tier S and for memory on L and XL;
  CUDA waited for the processor to compute the source field.
- **The MPI overlap did not help,** and we report it as a failed attempt.

Time of the whole run in seconds, before to after, with the speedup:

| Version | S | M | L | XL |
|---|---|---|---|---|
| OpenMP, 6 threads | 2.64 to 1.14 (2.3x) | 2.07 to 1.94 (1.1x) | 4.32 to 1.74 (2.5x) | 7.85 to 2.90 (2.7x) |
| MPI, 6 processes | 0.66 to 0.66 (1.0x) | 1.66 to 1.66 (1.0x) | 4.29 to 4.32 (1.0x) | 7.91 to 7.89 (1.0x) |
| CUDA, 32 members | 1.99 to 0.42 (4.7x) | 3.68 to 0.69 (5.3x) | 9.76 to 3.54 (2.8x) | 28.84 to 16.42 (1.8x) |

## Phase 2: one command to build and run everything

After the tools below are installed, open PowerShell in the repository root:

```
mingw32-make phase2
```

(On Linux: `make phase2`.) It builds the serial, OpenMP, MPI and CUDA versions,
runs every test, takes the timings, and writes everything to `results/phase2/`.
It takes about 14 minutes on our PC. There are no input files to download and
no random numbers: the instructor's generator `kit/smog_common.h` computes the
same inputs on every run.

Smaller steps:

| Command | What it does |
|---|---|
| `mingw32-make` | build the four versions only |
| `mingw32-make cpu` | build without CUDA (for a PC without an NVIDIA GPU) |
| `mingw32-make test` | build, then run the tests without the timings |
| `python tests/run_tests.py matrix` | one group of tests: `matrix`, `errors`, `determinism` or `gputools` |
| `python scripts/time_phase2.py` | the timings only |
| `bash tests/linux_checks.sh` | race check (OpenMP) and deadlock check (MPI), on Linux only |

### Tools we used

| Tool | Version | Needed for | Install on Windows (PowerShell as administrator) |
|---|---|---|---|
| Python | 3.12.10 | test and timing scripts, `compare.py` | `winget install Python.Python.3.12` |
| MSYS2 | 2026-12-16 | gives GCC and Make | `winget install MSYS2.MSYS2` |
| GCC with OpenMP, Make | 16.2.0, 4.4.1 | serial, OpenMP and MPI versions | in the MSYS2 window: `pacman -S mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-libgomp mingw-w64-ucrt-x86_64-make mingw-w64-ucrt-x86_64-msmpi` |
| Microsoft MPI | 10.1.3 | `mpiexec` | `winget install Microsoft.msmpi` |
| Visual Studio 2022 Build Tools | 17.14 | the C++ compiler that `nvcc` needs | `winget install Microsoft.VisualStudio.2022.BuildTools`, with the "Desktop development with C++" workload |
| CUDA Toolkit | 13.5 | CUDA version (`-arch=sm_120` for the RTX 50 series) | `winget install Nvidia.CUDA` |

`C:\msys64\ucrt64\bin` must be on the PATH.

### Run one version by hand

```
.\smog_serial.exe 120 32 mine.txt
$env:OMP_NUM_THREADS = 6; .\smog_omp.exe 120 32 mine.txt
mpiexec -n 6 .\smog_mpi.exe 120 32 mine.txt
.\smog_cuda.exe 120 32 mine.txt
python kit/compare.py kit/reference/ref_S_n120_M32.txt mine.txt
```

The arguments are the cells per side n (120, 480, 1200 or 2400 for tiers S, M, L
and XL), the number of members (1 to 32) and the output file. Options:
`--hours H` simulates only the first H hours, `--hotspots FILE` writes the top-20
hotspots of every hour, and `--probmap FILE` writes the 1 km exceedance-probability
map.

### Where each Phase 2 result comes from

| File in `results/phase2/` | Contents | Made by |
|---|---|---|
| `platform.txt` | the PC, compiler versions and driver | `python scripts/time_phase2.py` |
| `test_matrix.csv` | every version on tiers S, M, L and XL with 1 to 12 threads or processes, and the edge cases | `python tests/run_tests.py matrix` |
| `error_cases.txt` | wrong input must give a message, not a crash or a hang | `python tests/run_tests.py errors` |
| `determinism.txt` | each version run 10 times | `python tests/run_tests.py determinism` |
| `gpu_tools.txt` | NVIDIA compute-sanitizer: memory errors, leaks and shared-memory races | `python tests/run_tests.py gputools` |
| `linux_checks.txt` | ThreadSanitizer on the OpenMP version and SimGrid on the MPI version | `bash tests/linux_checks.sh`, on Linux |
| `timings.csv`, `timings_raw.csv` | minimum and median of 5 runs, and every single run | `python scripts/time_phase2.py` |

### Phase 2 results at a glance

All timings come from our PC (Intel Core i5-11400F, 32 GB, NVIDIA GeForce RTX 5060
Ti 16 GB, Windows 11), not from the course platform.

- **Tests:** 81 of 81 pass. Means and exposure are within 1e-12 of the reference;
  maxima, counts, hotspots and the 1 km map are identical to the serial baseline.
- **Repeated runs:** 10 runs of each version gave the same output file every time.
- **GPU checks:** NVIDIA's tools found no memory error, no leak and no race.
- **Linux checks:** ThreadSanitizer found no race in the OpenMP version, and SimGrid
  found no deadlock in the MPI version.

Time of the whole run in seconds, fastest of 5, with the speedup over serial:

| Version | S, 32 members, 48 h | M, 4 members, 48 h | L, 1 member, 12 h | XL, 1 member, 2 h |
|---|---|---|---|---|
| Serial | 2.97 | 8.39 | 6.82 | 10.48 |
| OpenMP, 6 threads | 2.54 (1.2x) | 1.97 (4.3x) | 4.05 (1.7x) | 7.65 (1.4x) |
| OpenMP, 12 threads | 4.46 (0.7x) | 2.45 (3.4x) | 4.13 (1.6x) | 7.84 (1.3x) |
| MPI, 6 processes | 0.58 (5.2x) | 1.46 (5.8x) | 4.05 (1.7x) | 7.67 (1.4x) |
| CUDA | 1.97 (1.5x) | 3.66 (2.3x) | 1.84 (3.7x) | 1.90 (5.5x) |

The GPU is best on the large grids and MPI on the small ones. OpenMP helps little
on tier S, because the threads wait for each other after every step and that
costs more than the small amount of work it saves.

These timings are from 30 December. They replace our first set of 29 December, in
which the OpenMP and MPI runs were 3% to 68% slower for a reason we do not know.

## The app: the same work from a page in the browser

`app/` is a small program with a graphical interface. It starts the programs of this
repository and shows their results, so the numbers are the same as on the command line.

| System | Start |
|---|---|
| Windows | double-click `app\start_windows.bat` (the first start downloads two Python packages into `app/.venv`) |
| Linux | `bash app/start_linux.sh` |

The page opens at `http://127.0.0.1:8765`. The tools listed under Phase 2 must be installed;
if the programs are not built yet, press **Build the programs**.

| Page | What it does |
|---|---|
| New forecast | choose the grid, members, hours and version (GPU or CPU), then run. The result shows the advice per district, requirements R1 to R6, the 1 km map, hotspots, hourly charts and the run time |
| Timings | all versions side by side, strong scaling or weak scaling: warm-up run, repeated runs, fastest and median, speedup, efficiency, CSV files |
| Tests | the test suite `tests/run_tests.py` |
| Saved runs | open, delete or compare runs, for example two grids: does the advice change? |

- Every result has a **Word report**, and its files can be downloaded.
- A forecast is checked with `kit/compare.py`: on grids S and M against the instructor's
  reference, on L and XL against a serial run of the same grid made in the app (1 member is enough).
- The app saves its runs in `app/runs/`, with the name of the computer, and never writes to
  `results/`. That folder is not in Git. Our official measurements stay the ones in `results/`.
- One job runs at a time, because two would disturb each other's times. **Stop** ends it.
- The server answers only this computer (127.0.0.1).

`python app/test_app.py` tests the app without a browser (about half a minute).
Tested on our Windows 11 PC. On Linux it has not been tried yet. The packages for Kali or Debian are:

```
sudo apt install build-essential openmpi-bin libopenmpi-dev python3-docx python3-matplotlib
make cpu
python3 app/test_app.py
```

| File in `app/` | Contents |
|---|---|
| `server.py` | answers the page; checks every value it sends |
| `jobs.py` | finds the versions that run here; runs forecasts, timings, tests and builds in the background |
| `results.py` | reads the output files; uses the decision rule of `scripts/advisory.py` |
| `report.py` | writes the Word report |
| `checks.py` | runs `tests/run_tests.py` with another output folder |
| `static/` | the page: `index.html`, `style.css`, `app.js` (the views) and `charts.js` (the charts and the map) |
| `test_app.py` | the test of the app |

## Repository layout

```
kit/                    instructor's kit v1.1, unchanged: generator header,
                        compare.py and the two reference outputs
src/smog_serial.c       serial baseline (Phase 1, unchanged)
src/smog_shared.h       what the parallel versions share: command line, the update
                        of one cell, top-20 list, 1 km map
src/smog_omp.c          OpenMP version: rows divided among threads
src/smog_mpi.c          MPI version: blocks of rows, halo exchange, Allreduce
src/smog_cuda.cu        CUDA version: 2D kernel, fields stay on the GPU
tests/run_tests.py      verification suite of Phases 2 and 3
tests/linux_checks.sh   race and deadlock checks with Linux tools
tests/bad_*.c           two small programs with a known mistake; the Linux tools
                        must find it
scripts/time_phase2.py  Phase 2 timings
scripts/run_phase3.py   Phase 3 measurements and complete forecasts
scripts/advisory.py     district advice from the forecast files
scripts/nvcc.bat        starts nvcc with Microsoft's compiler on the PATH
scripts/ (the others)   Phase 1 checks, timings and performance model
tools/bwbench.c         Phase 1 memory-bandwidth probe
tools/probe.c           Phase 3 probe: memory speed and barrier cost
results/phase2/         every Phase 2 result
results/phase3/         every Phase 3 result
results/ (the rest)     every Phase 1 result
app/                    the app: a page in the browser and its small server
docs/                   reports, figures and contribution log
Makefile                all builds
```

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

## Reproduce every Phase 1 result

```
mingw32-make phase1 pg            # first build the extra serial programs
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

The report's figures are drawn from these files by
`python docs/figures/make_figures.py` and `python docs/figures/make_gpu_figure.py`.

## How to add your work to this repository

1. Clone the repository and set your own identity so that your commits are
   yours: `git config user.name "Your Name"` and
   `git config user.email "<your GitHub email or noreply address>"`.
2. Before you push a change to the solver, run `python scripts/verify.py`. It
   must end with `ALL EXPECTED RESULTS HOLD`. The logs in `results/verify/`
   record each run's timing, so they change on every run. Use
   `git restore results/verify` unless you mean to update them.
3. Get the latest version first, then push to `main`: `git pull --rebase` and
   `git push`.
4. Write your own entries in the contribution log in `docs/`.

Our rules: `kit/` is never edited. Only the instructor's synthetic data goes
into this repository. Every timing is reported with the machine it ran on,
including results that go against our predictions.

## Sources and use

- `kit/` is the instructor's SmogCast Phase 1 kit v1.1 (13 December 2026). We
  use it unchanged, as the specification requires, and it belongs to the course.
- The code uses no other libraries than the C library, OpenMP, MPI and the CUDA
  runtime. The Linux checks use ThreadSanitizer (LLVM) and SimGrid.
- The app uses only the Python standard library and no web library. Its Word report uses
  python-docx and matplotlib.
- This repository is coursework for CC425 at UMT.
