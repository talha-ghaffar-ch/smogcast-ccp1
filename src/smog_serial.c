/* smog_serial.c -- SmogCast (CCP-1) serial baseline, Phase 1.
   CC425 Parallel and Distributed Computing, Fall 2026.
   Team: Talha Ghaffar, Filzah Khan Niazi, Syeda Maria Rizvi.

   The inputs, the statistics and the output line all come from the
   instructor's kit/smog_common.h, which is included unchanged. This file adds
   what the kit leaves to us: the time loop, the 5-point stencil update with
   double buffering, the 48-hour peak and the exceedance map.

   Usage:  smog_serial n M out.txt [options]
     n        cells per side: 120, 480, 1200, 2400 for tiers S, M, L, XL
     M        ensemble members, 1..32
     out.txt  one line per (member, hour) plus "# prob_sum N"; check it with
              python kit/compare.py kit/reference/<ref>.txt out.txt
   Options:
     --hours H        simulate only hours 0..H-1 (for timing the big tiers;
                      the output is then shorter than a reference file)
     --hotspots FILE  also write the top-20 hotspot cells of every member and hour
     --probmap FILE   also write the 1 km exceedance-probability map (CSV)
     --inplace        update the field in place, with no second grid. This is
                      WRONG on purpose: it shows why double buffering is needed.
     --info           print the grid and the work for n and M, then exit
   One line starting with TIMING goes to stderr at the end of every run.     */
#define _POSIX_C_SOURCE 200809L
#include <time.h>
#include "smog_common.h"

#ifndef SMOG_CFLAGS              /* the Makefile passes the real flags in */
#define SMOG_CFLAGS "unknown"
#endif
#define NHOT 20                  /* hotspot cells kept per (member, hour) */

/* ---- wall-clock timer: clock_gettime(CLOCK_MONOTONIC) --------------------- */
static double now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}
static double timer_res(void) {  /* resolution the system reports */
    struct timespec t; clock_getres(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}
static double timer_tick(void) { /* smallest step we actually observe */
    double best = 1.0;
    for (int r = 0; r < 200; r++) {
        double a = now(), b;
        while ((b = now()) == a) {}
        if (b - a < best) best = b - a;
    }
    return best;
}

/* ---- one time step on the interior cells ------------------------------------
   Cn = C + dt * (D - Ax - Ay - LAMBDA*C + S), every C on the right taken from
   the previous step (double buffering). The wind is the same at every cell for
   the whole hour, so the upwind side is picked once per hour, outside the
   loop: ox / oy is the offset of the neighbour the wind blows FROM, and
     u > 0:  u*(C - C_west)/dx = |u|/dx * (C - C[k-1])
     u <= 0: u*(C_east - C)/dx = |u|/dx * (C - C[k+1])
   which is the handout's upwind formula rewritten without a branch.          */
static void step(double *restrict Cn, const double *restrict C,
                 const double *restrict S, int n, double dt, double kd,
                 double cu, double cv, long ox, long oy) {
    const long w = n + 2;
    for (long j = 1; j <= n; j++) {
        const long row = j * w;
        for (long i = 1; i <= n; i++) {
            const long k = row + i;
            const double c  = C[k];
            const double D  = kd * (C[k + 1] + C[k - 1] + C[k + w] + C[k - w] - 4.0 * c);
            const double Ax = cu * (c - C[k + ox]);
            const double Ay = cv * (c - C[k + oy]);
            Cn[k] = c + dt * (D - Ax - Ay - LAMBDA * c + S[k]);
        }
    }
}

/* The same update written into the field it reads (Gauss-Seidel order). West
   and south neighbours are then already new values, so the result is wrong.
   Used only by --inplace to give evidence for the dependence analysis.      */
static void step_inplace(double *C, const double *S, int n, double dt, double kd,
                         double cu, double cv, long ox, long oy) {
    const long w = n + 2;
    for (long j = 1; j <= n; j++)
        for (long i = 1; i <= n; i++) {
            const long k = j * w + i;
            const double c  = C[k];
            const double D  = kd * (C[k + 1] + C[k - 1] + C[k + w] + C[k - w] - 4.0 * c);
            const double Ax = cu * (c - C[k + ox]);
            const double Ay = cv * (c - C[k + oy]);
            C[k] = c + dt * (D - Ax - Ay - LAMBDA * c + S[k]);
        }
}

/* ---- top-20 hotspots of one end-of-hour field --------------------------------
   Kept sorted by concentration, highest first. Ties go to the cell that comes
   first in memory order (smaller j, then smaller i), so the list is the same
   on every run and on every platform that computes the same values.         */
typedef struct { double c; int i, j; } Hot;
static void hotspots(const double *C, int n, Hot *top, int *cnt) {
    const long w = n + 2; *cnt = 0;
    for (int j = 1; j <= n; j++)
        for (int i = 1; i <= n; i++) {
            double c = C[(long)j * w + i];
            if (*cnt == NHOT && !(c > top[NHOT - 1].c)) continue;
            int p = (*cnt < NHOT) ? (*cnt)++ : NHOT - 1;   /* slot to fill */
            while (p > 0 && c > top[p - 1].c) { top[p] = top[p - 1]; p--; }
            top[p].c = c; top[p].i = i; top[p].j = j;
        }
}

static void usage(void) {
    fprintf(stderr, "usage: smog_serial n M out.txt [--hours H] [--hotspots FILE] "
                    "[--probmap FILE] [--inplace] [--info]\n");
    exit(2);
}

int main(int argc, char **argv) {
    if (argc < 3) usage();
    const int n = atoi(argv[1]), M = atoi(argv[2]);
    const char *out = NULL, *hotfile = NULL, *probfile = NULL;
    int hours = HOURS, inplace = 0, info = 0;
    for (int a = 3; a < argc; a++) {
        if (!strcmp(argv[a], "--hours") && a + 1 < argc) hours = atoi(argv[++a]);
        else if (!strcmp(argv[a], "--hotspots") && a + 1 < argc) hotfile = argv[++a];
        else if (!strcmp(argv[a], "--probmap") && a + 1 < argc) probfile = argv[++a];
        else if (!strcmp(argv[a], "--inplace")) inplace = 1;
        else if (!strcmp(argv[a], "--info")) info = 1;
        else if (argv[a][0] != '-' && !out) out = argv[a];
        else usage();
    }
    if (n < 3 || M < 1 || M > 32 || hours < 1 || hours > HOURS) usage();

    const Grid g = make_grid(n);
    const long w = n + 2;
    const size_t N = (size_t)w * w;                     /* cells incl. ghost ring */
    const double updates = (double)M * hours * g.steps_per_hour * (double)n * n;
    const double mbytes = (4.0 * sizeof(double) + sizeof(int)) * N / 1e6;
    if (info) {
        printf("n %d  dx %.6g m  dt %.6g s  steps/hour %d  steps(48h) %d  "
               "updates/member(48h) %.4g  field %.3g MB  allocated %.3g MB\n",
               n, g.dx, g.dt, g.steps_per_hour, HOURS * g.steps_per_hour,
               (double)HOURS * g.steps_per_hour * n * n, N * 8.0 / 1e6, mbytes);
        return 0;
    }
    if (!out) usage();

    double *C    = malloc(N * sizeof *C);     /* field at the current step      */
    double *Cn   = malloc(N * sizeof *Cn);    /* field at the next step         */
    double *S    = calloc(N, sizeof *S);      /* emission rate of this hour     */
    double *peak = malloc(N * sizeof *peak);  /* 48-hour peak of each cell      */
    int    *exc  = calloc(N, sizeof *exc);    /* members whose peak > TAU2      */
    FILE *f = fopen(out, "w");
    FILE *fh = hotfile ? fopen(hotfile, "w") : NULL;
    if (!C || !Cn || !S || !peak || !exc) {
        fprintf(stderr, "out of memory (%.1f MB needed)\n", mbytes); return 1;
    }
    if (!f)                { fprintf(stderr, "cannot write %s\n", out);     return 1; }
    if (hotfile && !fh)    { fprintf(stderr, "cannot write %s\n", hotfile); return 1; }
    if (fh) fprintf(fh, "# m h rank i j x_km y_km C_ug_m3\n");

    const double kd = KDIFF / (g.dx * g.dx);
    double t_init = 0, t_host = 0, t_stencil = 0, t_reduce = 0, t_output = 0;
    const double t_start = now();                       /* timed region starts */

    for (int m = 0; m < M; m++) {
        double ta = now();
        for (size_t k = 0; k < N; k++) { C[k] = CBG; Cn[k] = CBG; peak[k] = 0.0; }
        t_init += now() - ta;

        for (int h = 0; h < hours; h++) {
            /* per-hour host work: wind, source field, ghost ring in BOTH grids */
            ta = now();
            double u, v; wind(m, h, &u, &v);
            fill_source(S, n, n, 1, g.dx, h);
            set_ghosts(C, n, n, 1, 1, h);
            set_ghosts(Cn, n, n, 1, 1, h);
            const double cu = fabs(u) / g.dx, cv = fabs(v) / g.dx;
            const long ox = (u > 0) ? -1 : 1, oy = (v > 0) ? -w : w;
            double tb = now(); t_host += tb - ta;

            /* the stencil: steps_per_hour steps with this hour's values */
            for (int s = 0; s < g.steps_per_hour; s++) {
                if (inplace) { step_inplace(C, S, n, g.dt, kd, cu, cv, ox, oy); continue; }
                step(Cn, C, S, n, g.dt, kd, cu, cv, ox, oy);
                double *t = C; C = Cn; Cn = t;              /* swap the buffers */
            }
            double tc = now(); t_stencil += tc - tb;

            /* hourly reductions on the end-of-hour field, and the 48-hour peak */
            Stats st; stats_zero(&st);
            accum_stats(C, n, n, 1, g.dx, &st);
            for (long j = 1; j <= n; j++)
                for (long i = 1; i <= n; i++) {
                    const long k = j * w + i;
                    if (C[k] > peak[k]) peak[k] = C[k];
                }
            Hot top[NHOT]; int nt = 0;
            if (fh) hotspots(C, n, top, &nt);
            double td = now(); t_reduce += td - tc;

            /* output: the line compare.py checks, labelled with hour h + 1 */
            write_stats(f, m, h + 1, &st, n, g.dx);
            for (int r = 0; r < nt; r++)
                fprintf(fh, "%d %d %d %d %d %.3f %.3f %.12e\n", m, h + 1, r + 1,
                        top[r].i, top[r].j, (top[r].i - 0.5) * g.dx / 1000.0,
                        (top[r].j - 0.5) * g.dx / 1000.0, top[r].c);
            t_output += now() - td;
        }
        /* after the last hour: does this member's peak exceed 250 in each cell? */
        ta = now();
        for (long j = 1; j <= n; j++)
            for (long i = 1; i <= n; i++) exc[j * w + i] += (peak[j * w + i] > TAU2);
        t_reduce += now() - ta;
    }

    double ta = now();
    long long prob_sum = 0;
    for (long j = 1; j <= n; j++)
        for (long i = 1; i <= n; i++) prob_sum += exc[j * w + i];
    fprintf(f, "# prob_sum %lld\n", prob_sum);
    fclose(f);
    if (fh) fclose(fh);
    t_output += now() - ta;
    const double t_total = now() - t_start;             /* timed region ends */

    /* Optional 1 km probability map (R5): the fraction of (member, fine cell)
       pairs inside each 1 km square whose 48-hour peak is above 250 ug/m^3.
       Written after the timed region; it is done once and is tiny.          */
    if (probfile) {
        const int K = 120;                               /* 1 km squares per side */
        double *cnt = calloc((size_t)K * K, sizeof *cnt), *hit = calloc((size_t)K * K, sizeof *hit);
        FILE *fp = fopen(probfile, "w");
        if (!cnt || !hit || !fp) { fprintf(stderr, "cannot write %s\n", probfile); return 1; }
        for (int j = 1; j <= n; j++)
            for (int i = 1; i <= n; i++) {
                int I = (int)((i - 0.5) * g.dx / 1000.0), J = (int)((j - 0.5) * g.dx / 1000.0);
                cnt[J * K + I] += M; hit[J * K + I] += exc[(long)j * w + i];
            }
        for (int J = 0; J < K; J++)                      /* first line = south */
            for (int I = 0; I < K; I++)
                fprintf(fp, "%.6f%c", cnt[J * K + I] > 0 ? hit[J * K + I] / cnt[J * K + I] : 0.0,
                        I < K - 1 ? ',' : '\n');           /* n < 120 leaves squares empty */
        fclose(fp); free(cnt); free(hit);
    }

    fprintf(stderr,
            "TIMING n=%d M=%d hours=%d steps_per_hour=%d inplace=%d hotspots=%d "
            "total=%.6f init=%.6f host=%.6f stencil=%.6f reduce=%.6f output=%.6f "
            "updates=%.6e ns_per_update=%.4f mem_MB=%.2f timer_res=%.3e timer_tick=%.3e "
            "prob_sum=%lld cc=\"%s\" flags=\"%s\"\n",
            n, M, hours, g.steps_per_hour, inplace, fh != NULL,
            t_total, t_init, t_host, t_stencil, t_reduce, t_output,
            updates, 1e9 * t_stencil / updates, mbytes, timer_res(), timer_tick(),
            prob_sum, __VERSION__, SMOG_CFLAGS);
    free(C); free(Cn); free(S); free(peak); free(exc);
    return 0;
}
