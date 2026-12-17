/* smog_common.h -- shared parameters, synthetic inputs and hourly statistics
   for CCP-1 SmogCast reference solutions (serial, OpenMP, MPI, CUDA).
   Version 1.1 (13 Dec 2026). This header is the instructor generator.

   CONVENTIONS (see the SmogCast Data and Reference Specification v1.1)
   - Domain 120 km x 120 km, n x n cells, dx = 120000 / n m.
   - i counts cells along x (west -> east), j along y (south -> north), both 1..n.
     Cell (i, j) has its centre at x = (i - 0.5) dx, y = (j - 0.5) dx.
   - Fields are (n+2) x (n+2) doubles with a one-cell ghost ring, stored row by
     row, one row per j:  C[(size_t)j * (n + 2) + i].  This is the lectures'
     u[row][col] layout with row = y and col = x; only the letter names differ.
   - u is the x (eastward) wind, v the y (northward) wind, m/s.
   - emission() returns a concentration tendency in ug m^-3 s^-1; the update
     multiplies it by dt (s).
   - Hour index h = 0..47 is used directly by wind(), emission() and
     east_inflow(); statistics after hour h are labelled h + 1 (1..48).
   - Ghost ring: west, south, north = CBG; east = east_inflow(h); held for the
     whole hour and set in BOTH buffers (the update never writes ghosts).
   - The 48-hour peak of a cell is the maximum over the 48 end-of-hour fields,
     not over every time step.
   v1.1 changes: district means use the true cell count of each district (no
   change when 3 divides n); the step count is rounded robustly at the
   stability limit (no change for the four tiers). */
#ifndef SMOG_COMMON_H
#define SMOG_COMMON_H
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define L_DOMAIN 120000.0  /* domain side, m                    */
#define KDIFF    50.0      /* eddy diffusivity, m^2/s           */
#define LAMBDA   1.0e-5    /* decay rate, 1/s                   */
#define UMAX     3.0       /* bound on |u| and |v|, m/s         */
#define HOURS    48
#define NDIST    9         /* 3 x 3 districts                   */
#define CBG      40.0      /* background PM2.5, ug/m^3          */
#define TAU1     150.0     /* client thresholds, ug/m^3         */
#define TAU2     250.0
#define BAND     1.0e-6    /* borderline band around a threshold */
#define PI       3.14159265358979323846

typedef struct { int n; double dx, dt; int steps_per_hour; } Grid;
typedef struct { double dsum[NDIST], dmax[NDIST], expo; long exc[2], border[2]; } Stats;

/* Largest stable dt that divides one hour into an integer number of steps. */
static inline Grid make_grid(int n) {
    Grid g; g.n = n; g.dx = L_DOMAIN / n;
    double dtmax = 0.9 / ((2.0 * UMAX) / g.dx + 4.0 * KDIFF / (g.dx * g.dx));
    /* L and XL sit exactly on the limit (3600 / dtmax = 320, 800); the small
       margin stops a rounding error from adding a step. */
    g.steps_per_hour = (int)ceil(3600.0 / dtmax - 1e-9);
    g.dt = 3600.0 / g.steps_per_hour;
    return g;
}
/* Spatially uniform wind for ensemble member m at hour h (speed 0.4-2.8 m/s). */
static inline void wind(int m, int h, double *u, double *v) {
    double th = 0.35 * h + 0.6 * sin(0.21 * h) + 0.17 * m;
    double sp = 1.6 + 1.2 * sin(0.13 * h + 0.5 * m);
    *u = sp * cos(th); *v = sp * sin(th);
}
/* Emission rate (ug/m^3/s) at cell centre (x, y) during hour h. */
static inline double emission(double x, double y, int h) {
    double di = 0.6 + 0.4 * sin(2.0 * PI * ((h % 24) - 6) / 24.0);
    double cx = x - 60000.0, cy = y - 60000.0, r = sqrt(cx * cx + cy * cy);
    double s = 8.0e-3 * di * exp(-r * r / (2.0 * 12000.0 * 12000.0));  /* urban area  */
    s += 6.0e-2 * di * exp(-pow((r - 15000.0) / 800.0, 2));            /* ring road  */
    s += 4.0e-2 * di * exp(-pow((y - 60000.0) / 600.0, 2));            /* E-W artery */
    s += 4.0e-2 * di * exp(-pow((x - 55000.0) / 600.0, 2));            /* N-S artery */
    s += 6.0e-2 * exp(-((x - 85000.0) * (x - 85000.0) +
                        (y - 30000.0) * (y - 30000.0)) / (2.0 * 3000.0 * 3000.0)); /* kilns */
    return s;
}
static inline double east_inflow(int h) {      /* crop-burning smoke entering from the east */
    return 60.0 + 70.0 * (1.0 + cos(2.0 * PI * (h - 2) / 24.0));
}
static inline double population(double x, double y) {
    double cx = x - 60000.0, cy = y - 60000.0;
    return 1.0 + 20.0 * exp(-(cx * cx + cy * cy) / (2.0 * 12000.0 * 12000.0));
}
static inline int district(int i, int j, int n) {   /* i, j are 1-based global indices */
    return ((j - 1) * 3 / n) * 3 + ((i - 1) * 3 / n);
}
/* Fill emission rows [j0, j0+nloc) of a local (nloc+2) x (n+2) array. */
static inline void fill_source(double *S, int n, int nloc, int j0, double dx, int h) {
    int w = n + 2;
    for (int jl = 1; jl <= nloc; jl++)
        for (int i = 1; i <= n; i++)
            S[(size_t)jl * w + i] = emission((i - 0.5) * dx, (j0 + jl - 1 - 0.5) * dx, h);
}
/* Accumulate hourly statistics over local rows (serial reference). */
static inline void accum_stats(const double *C, int n, int nloc, int j0, double dx, Stats *st) {
    int w = n + 2;
    for (int jl = 1; jl <= nloc; jl++) {
        int j = j0 + jl - 1;
        for (int i = 1; i <= n; i++) {
            double c = C[(size_t)jl * w + i];
            int d = district(i, j, n);
            st->dsum[d] += c;
            if (c > st->dmax[d]) st->dmax[d] = c;
            st->expo += population((i - 0.5) * dx, (j - 0.5) * dx) * c;
            st->exc[0] += (c > TAU1); st->exc[1] += (c > TAU2);
            st->border[0] += (fabs(c - TAU1) < BAND); st->border[1] += (fabs(c - TAU2) < BAND);
        }
    }
}
static inline void stats_zero(Stats *st) { memset(st, 0, sizeof *st); }
/* Normalize sums into means and exposure, then print one line per (member, hour). */
static inline void write_stats(FILE *f, int m, int h, const Stats *st, int n, double dx) {
    static int cached_n = -1; static double popsum = 0.0;   /* constant: compute once */
    static double cnt[NDIST];                                /* cells per district    */
    if (cached_n != n) {
        popsum = 0.0; cached_n = n;
        for (int d = 0; d < NDIST; d++) cnt[d] = 0.0;
        for (int j = 1; j <= n; j++) for (int i = 1; i <= n; i++) {
            popsum += population((i - 0.5) * dx, (j - 0.5) * dx);
            cnt[district(i, j, n)] += 1.0;
        }
    }
    fprintf(f, "%d %d", m, h);
    for (int d = 0; d < NDIST; d++) fprintf(f, " %.12e", st->dsum[d] / cnt[d]);
    for (int d = 0; d < NDIST; d++) fprintf(f, " %.12e", st->dmax[d]);
    fprintf(f, " %.12e %ld %ld %ld %ld\n", st->expo / popsum, st->exc[0], st->exc[1],
            st->border[0], st->border[1]);
}
/* Set the ghost ring: east boundary carries inflow, other sides background. */
static inline void set_ghosts(double *C, int n, int nloc, int has_south, int has_north, int h) {
    int w = n + 2; double ce = east_inflow(h);
    for (int jl = 0; jl <= nloc + 1; jl++) { C[(size_t)jl * w] = CBG; C[(size_t)jl * w + n + 1] = ce; }
    if (has_south) for (int i = 0; i <= n + 1; i++) C[i] = CBG;
    if (has_north) for (int i = 0; i <= n + 1; i++) C[(size_t)(nloc + 1) * w + i] = CBG;
    if (has_south) C[n + 1] = ce;
    if (has_north) C[(size_t)(nloc + 1) * w + n + 1] = ce;
}
#endif
