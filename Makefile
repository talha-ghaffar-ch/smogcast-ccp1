# SmogCast (CCP-1) Phase 1 build.
# Windows (MinGW-w64 GCC):  mingw32-make        Linux / lab:  make
#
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
# works whether make runs recipes through cmd.exe or through an sh.exe on PATH
RM  = python -c "import os, sys; [os.remove(f) for f in sys.argv[1:] if os.path.exists(f)]"
# gprof's sampler cannot map addresses in a relocatable (ASLR) Windows binary
PGLINK = -no-pie -Wl,--disable-dynamicbase
else
EXE =
RM  = rm -f
PGLINK =
endif

SRC  = src/smog_serial.c
DEPS = $(SRC) kit/smog_common.h

all: smog_serial$(EXE) smog_serial_fma$(EXE) smog_serial_O2$(EXE) smog_serial_O0$(EXE) bwbench$(EXE)

pg: smog_serial_pg$(EXE)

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
	$(RM) smog_serial$(EXE) smog_serial_fma$(EXE) smog_serial_O2$(EXE) smog_serial_O0$(EXE) smog_serial_pg$(EXE) bwbench$(EXE) gmon.out

.PHONY: all pg clean
