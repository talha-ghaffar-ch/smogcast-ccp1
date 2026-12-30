# SmogCast (CCP-1) build.
# Windows (MinGW-w64 GCC):  mingw32-make        Linux / lab:  make
#
#   make phase2      ONE COMMAND: build everything, run every test, take the timings
#   make             build the serial, OpenMP, MPI and CUDA versions
#   make cpu         the same without CUDA (for a machine without an NVIDIA GPU)
#   make test        run the verification suite (tests/run_tests.py)
#   make phase3      build, re-test with the Phase 3 optimisations on, measure, and
#                    run the full forecasts
#   make phase1      the extra serial builds that the Phase 1 report compares
#   make clean       delete the programs
#
# The programs are made for the processor of this computer (-march=native), so build them
# again on every other computer. To make programs that you can copy to another one:
#   make clean, then  make cpu OPT="-O2 -static"
#
# Phase 2 programs:
#   smog_omp         OpenMP version           (same flags as smog_serial)
#   smog_mpi         MPI version              (same flags as smog_serial)
#   smog_cuda        CUDA version             (nvcc -O3 -arch=all-major --fmad=false)
#
# Phase 1 programs:
#   smog_serial      official baseline build  (-O3 -march=native)
#   smog_serial_fma  same, but lets GCC fuse multiply-adds (-ffp-contract=fast):
#                    different rounding, used to test numerical robustness.
#                    (In strict -std=c11 mode GCC does not fuse them, so the
#                    three other builds compute bit-identical results.)
#   smog_serial_O2   portable build           (-O2, no CPU-specific code)
#   smog_serial_O0   unoptimised build        (-O0, checks the result does not
#                                              depend on optimisation)
#   smog_serial_pg   gprof profiling build    (-O2 -pg, no inlining of our functions)
#   bwbench          memory-bandwidth probe used by the performance model

# make's built-in default for CC is "cc", which MinGW does not provide, so a
# CC that was not set by the user falls back to gcc.
CC     ?= gcc
ifeq ($(CC),cc)
CC     = gcc
endif
STD    = -std=c11 -Wall -Wextra -Ikit
OPT    = -O3 -march=native
LIBS   = -lm

ifeq ($(OS),Windows_NT)
EXE = .exe
# always cmd.exe, also when make is started from Git Bash
SHELL = cmd.exe
RM  = python -c "import os, sys; [os.remove(f) for f in sys.argv[1:] if os.path.exists(f)]"
# gprof's sampler cannot map addresses in a relocatable (ASLR) Windows binary
PGLINK = -no-pie -Wl,--disable-dynamicbase
PYTHON = python
NVCC   = scripts\nvcc.bat
else
EXE =
RM  = rm -f
PGLINK =
PYTHON = python3
NVCC   = nvcc
endif
# all-major: machine code for every generation of NVIDIA cards that this CUDA Toolkit supports.
# For our card and the lab's RTX 5090 it is the same code as with -arch=sm_120.
ARCH    = -arch=all-major
NVFLAGS = -O3 $(ARCH) --fmad=false
FMAFLAGS = -O3 $(ARCH) --fmad=true

SRC  = src/smog_serial.c
DEPS = $(SRC) kit/smog_common.h

all: cpu smog_cuda$(EXE)

cpu: smog_serial$(EXE) smog_omp$(EXE) smog_mpi$(EXE)

phase2: all
	$(PYTHON) tests/run_tests.py
	$(PYTHON) scripts/time_phase2.py

phase3: all probe$(EXE) smog_cuda_fma$(EXE)
	$(PYTHON) tests/run_tests.py optimized
	$(PYTHON) scripts/run_phase3.py
	$(PYTHON) scripts/advisory.py

test: all
	$(PYTHON) tests/run_tests.py

phase1: smog_serial$(EXE) smog_serial_fma$(EXE) smog_serial_O2$(EXE) smog_serial_O0$(EXE) smog_serial_pg$(EXE) bwbench$(EXE)

# ---- Phase 2 -----------------------------------------------------------------
smog_omp$(EXE): src/smog_omp.c src/smog_shared.h kit/smog_common.h
	$(CC) $(STD) $(OPT) -fopenmp "-DSMOG_CFLAGS=\"$(OPT) -fopenmp\"" -o $@ src/smog_omp.c $(LIBS)

smog_mpi$(EXE): src/smog_mpi.c src/smog_shared.h kit/smog_common.h
	mpicc $(STD) $(OPT) "-DSMOG_CFLAGS=\"$(OPT)\"" -o $@ src/smog_mpi.c $(LIBS)

smog_cuda$(EXE): src/smog_cuda.cu src/smog_shared.h kit/smog_common.h
	$(NVCC) $(NVFLAGS) "-DSMOG_CFLAGS=\"$(NVFLAGS)\"" -Ikit -o $@ src/smog_cuda.cu

# ---- Phase 3 (diagnosis only) ---------------------------------------------------
probe$(EXE): tools/probe.c
	$(CC) $(STD) $(OPT) -fopenmp -o $@ tools/probe.c

# the same program, but the GPU may fuse a multiplication and an addition
smog_cuda_fma$(EXE): src/smog_cuda.cu src/smog_shared.h kit/smog_common.h
	$(NVCC) $(FMAFLAGS) "-DSMOG_CFLAGS=\"$(FMAFLAGS)\"" -Ikit -o $@ src/smog_cuda.cu

# ---- Phase 1 -----------------------------------------------------------------
smog_serial$(EXE): $(DEPS)
	$(CC) $(STD) $(OPT) "-DSMOG_CFLAGS=\"$(OPT)\"" -o $@ $(SRC) $(LIBS)

smog_serial_fma$(EXE): $(DEPS)
	$(CC) $(STD) $(OPT) -ffp-contract=fast "-DSMOG_CFLAGS=\"$(OPT) -ffp-contract=fast\"" -o $@ $(SRC) $(LIBS)

smog_serial_O2$(EXE): $(DEPS)
	$(CC) $(STD) -O2 "-DSMOG_CFLAGS=\"-O2\"" -o $@ $(SRC) $(LIBS)

smog_serial_O0$(EXE): $(DEPS)
	$(CC) $(STD) -O0 "-DSMOG_CFLAGS=\"-O0\"" -o $@ $(SRC) $(LIBS)

smog_serial_pg$(EXE): $(DEPS)
	$(CC) $(STD) -O2 -pg -fno-inline $(PGLINK) "-DSMOG_CFLAGS=\"-O2 -pg\"" -o $@ $(SRC) $(LIBS)

bwbench$(EXE): tools/bwbench.c
	$(CC) -std=c11 -Wall -Wextra $(OPT) -o $@ tools/bwbench.c $(LIBS)

clean:
	$(RM) smog_serial$(EXE) smog_serial_fma$(EXE) smog_serial_O2$(EXE) smog_serial_O0$(EXE) smog_serial_pg$(EXE) bwbench$(EXE) gmon.out smog_omp$(EXE) smog_mpi$(EXE) smog_cuda$(EXE) probe$(EXE) smog_cuda_fma$(EXE)

.PHONY: all cpu phase2 phase3 test phase1 clean
