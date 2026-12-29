/* smog_shared.h -- the parts that the OpenMP, MPI and CUDA versions share.
   CC425 Parallel and Distributed Computing, Fall 2026, Phase 2.
   Team: Talha Ghaffar, Filzah Khan Niazi, Syeda Maria Rizvi.

   The inputs and the statistics come from the instructor's kit/smog_common.h.
   This file adds what all three parallel versions need in the same form:
     1. the command line            2. the update of one cell
     3. the top-20 hotspot list     4. the 1 km probability map
     5. the TIMING line
   It is plain C that also compiles as C++, because nvcc is a C++ compiler.
   Keeping one copy of the cell update means that every version does the same
   arithmetic in the same order, so every cell gets the same bits.            */
#ifndef SMOG_SHARED_H
#define SMOG_SHARED_H
#include "smog_common.h"

/* nvcc must also compile some functions for the GPU; gcc ignores this word. */
#ifdef __CUDACC__
#define HOST_DEVICE __host__ __device__
#else
#define HOST_DEVICE
#endif

/* ---- 1. command line:  program n M out.txt [options] --------------------- */
typedef struct {
    int n, M, hours;            /* cells per side, members, hours to simulate */
    const char *out;            /* statistics file, checked by compare.py     */
    const char *hotfile;        /* --hotspots FILE, or NULL                   */
    const char *probfile;       /* --probmap FILE, or NULL                    */
    int tune;                   /* the Phase 3 optimisation; 0 = off          */
} Options;

/* Returns 1 if the command line is valid, 0 if not. Each version has one Phase 3
   optimisation with its own switch: --block, --overlap or --keepsource.      */
static inline int read_options(int argc, char **argv, Options *o, const char *tune_switch) {
    o->n = o->M = 0; o->hours = HOURS; o->tune = 0;
    o->out = o->hotfile = o->probfile = NULL;
    if (argc < 4) return 0;
    o->n = atoi(argv[1]); o->M = atoi(argv[2]); o->out = argv[3];
    for (int a = 4; a < argc; a += 2) {
        if (a + 1 >= argc) return 0;                 /* option without a value */
        if      (!strcmp(argv[a], "--hours"))    o->hours    = atoi(argv[a + 1]);
        else if (!strcmp(argv[a], "--hotspots")) o->hotfile  = argv[a + 1];
        else if (!strcmp(argv[a], "--probmap"))  o->probfile = argv[a + 1];
        else if (!strcmp(argv[a], tune_switch))  o->tune     = atoi(argv[a + 1]);
        else return 0;
    }
    return o->tune >= 0 && o->tune <= 64 && o->n >= 3 && o->M >= 1 && o->M <= 32 && o->hours >= 1 && o->hours <= HOURS;
}
#define USAGE "usage: %s n M out.txt [--hours H] [--hotspots FILE] [--probmap FILE] [%s K]\n" \
              "       n >= 3 cells per side, M = 1..32 members, H = 1..48 hours\n"

/* ---- 2. the update of one cell -------------------------------------------- */
/* Everything that stays constant during one hour. */
typedef struct {
    double dt, kd;              /* time step; K / dx^2                        */
    double cu, cv;              /* |u| / dx and |v| / dx                      */
    long ox, oy;                /* offset of the upwind neighbour in x and y  */
} Coef;

static inline Coef make_coef(Grid g, int m, int h) {
    const long w = g.n + 2;
    double u, v; wind(m, h, &u, &v);
    Coef a;
    a.dt = g.dt;                a.kd = KDIFF / (g.dx * g.dx);
    a.cu = fabs(u) / g.dx;      a.cv = fabs(v) / g.dx;
    a.ox = (u > 0) ? -1 : 1;    a.oy = (v > 0) ? -w : w;
    return a;
}

/* New value of cell k. It reads the old field C only (double buffering). */
HOST_DEVICE static inline double new_value(const double *C, const double *S,
                                           long k, long w, Coef a) {
    const double c  = C[k];
    const double D  = a.kd * (C[k + 1] + C[k - 1] + C[k + w] + C[k - w] - 4.0 * c);
    const double Ax = a.cu * (c - C[k + a.ox]);
    const double Ay = a.cv * (c - C[k + a.oy]);
    return c + a.dt * (D - Ax - Ay - LAMBDA * c + S[k]);
}

/* ---- 3. the 20 highest cells of one end-of-hour field --------------------- */
#define NHOT 20
typedef struct { double c; int i, j; } Hot;
typedef struct { Hot h[NHOT]; int count; } HotList;  /* sorted, highest first */

/* Does a rank above b? A tie goes to the smaller j, then the smaller i. No two
   cells are equal in this order, so the final list does not depend on which
   thread, rank or GPU block is merged first.                                 */
HOST_DEVICE static inline int hot_above(Hot a, Hot b) {
    if (a.c != b.c) return a.c > b.c;
    if (a.j != b.j) return a.j < b.j;
    return a.i < b.i;
}
/* Insert a cell into the sorted list if it belongs there. */
HOST_DEVICE static inline void hot_add(HotList *top, Hot x) {
    if (top->count == NHOT && !hot_above(x, top->h[NHOT - 1])) return;
    int p = (top->count < NHOT) ? top->count++ : NHOT - 1;      /* free slot */
    while (p > 0 && hot_above(x, top->h[p - 1])) { top->h[p] = top->h[p - 1]; p--; }
    top->h[p] = x;
}
static inline void hot_merge(HotList *top, const HotList *other) {
    for (int r = 0; r < other->count; r++) hot_add(top, other->h[r]);
}
static inline void hot_write(FILE *f, int m, int h, const HotList *top, double dx) {
    for (int r = 0; r < top->count; r++)
        fprintf(f, "%d %d %d %d %d %.3f %.3f %.12e\n", m, h, r + 1,
                top->h[r].i, top->h[r].j, (top->h[r].i - 0.5) * dx / 1000.0,
                (top->h[r].j - 0.5) * dx / 1000.0, top->h[r].c);
}

/* ---- 4. 1 km exceedance-probability map (120 x 120 squares) ---------------- */
#define KM 120
/* Add up, per 1 km square, the cells (cnt) and the exceedances (hit) of the
   local rows j0 .. j0+nloc-1. exc[] counts, for every cell, the members whose
   48-hour peak was above 250 ug/m^3.                                         */
static inline void probmap_add(double *cnt, double *hit, const int *exc,
                               int n, int nloc, int j0, double dx) {
    const long w = n + 2;
    for (int jl = 1; jl <= nloc; jl++)
        for (int i = 1; i <= n; i++) {
            const int I = (int)((i - 0.5) * dx / 1000.0);
            const int J = (int)((j0 + jl - 1 - 0.5) * dx / 1000.0);
            cnt[J * KM + I] += 1.0;
            hit[J * KM + I] += exc[jl * w + i];
        }
}
/* Probability = exceedances / (cells x members). The first line is the south. */
static inline void probmap_write(FILE *f, const double *cnt, const double *hit, int M) {
    for (int J = 0; J < KM; J++)
        for (int I = 0; I < KM; I++) {
            const double total = cnt[J * KM + I] * M;
            fprintf(f, "%.6f%c", total > 0 ? hit[J * KM + I] / total : 0.0,
                    I < KM - 1 ? ',' : '\n');
        }
}

/* ---- 5. the TIMING line that the scripts read ------------------------------ */
#ifndef __VERSION__             /* Microsoft's compiler does not define it */
#define __VERSION__ "nvcc with MSVC host compiler"
#endif
#ifndef SMOG_CFLAGS             /* the Makefile passes the real flags in */
#define SMOG_CFLAGS "unknown"
#endif
/* copy = the part of host that copies the source field to the GPU (CUDA only) */
typedef struct { double total, init, host, stencil, halo, reduce, output, copy; } Times;
static inline void print_timing(const char *version, int workers, const Options *o,
                                Grid g, const Times *t, long long prob_sum) {
    const double updates = (double)o->M * o->hours * g.steps_per_hour * g.n * (double)g.n;
    fprintf(stderr,
            "TIMING version=%s workers=%d n=%d M=%d hours=%d total=%.6f init=%.6f "
            "host=%.6f stencil=%.6f halo=%.6f reduce=%.6f output=%.6f copy=%.6f tune=%d "
            "ns_per_update=%.4f prob_sum=%lld cc=\"%s\" flags=\"%s\"\n",
            version, workers, o->n, o->M, o->hours, t->total, t->init, t->host,
            t->stencil, t->halo, t->reduce, t->output, t->copy, o->tune, 1e9 * t->stencil / updates,
            prob_sum, __VERSION__, SMOG_CFLAGS);
}
#endif
