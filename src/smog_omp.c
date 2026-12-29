/* smog_omp.c -- SmogCast (CCP-1), OpenMP version, Phase 2 (A2.1).
   CC425 Parallel and Distributed Computing, Fall 2026.
   Team: Talha Ghaffar, Filzah Khan Niazi, Syeda Maria Rizvi.

   Idea: the rows j = 1..n of the grid are divided among the threads.
     - schedule(static): every row costs the same, so equal blocks of rows
       balance the work, and each thread keeps the same rows in every step.
     - Every step reads C and writes Cn, so no thread reads a cell that another
       thread is writing: there is no data race.
     - The barrier at the end of "omp for" makes all threads finish step s
       before any thread starts step s+1.
     - The hourly statistics use array reductions: every thread adds into its
       own private copy of dsum[9], dmax[9], ... and OpenMP combines the copies.
     - default(none) makes us state the scope of every variable.

   Phase 3 (A3.2), cache blocking, switched on with --block K: a thread takes a
   small block of rows through K time steps while the block is in the cache, and
   only then moves on. The memory is read once per K steps instead of once per
   step, and there is one barrier per K steps instead of one per step.

   Usage:  smog_omp n M out.txt [--hours H] [--hotspots FILE] [--probmap FILE] [--block K]
   The number of threads is set with OMP_NUM_THREADS.                         */
#define _POSIX_C_SOURCE 200809L
#include <time.h>
#include <omp.h>
#include "smog_shared.h"

/* The timer of the serial baseline. (omp_get_wtime moves in steps of 1 ms with
   GCC on Windows, which is too coarse for one hour of tier S.)               */
static double now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}

static double *new_buffer(size_t cells) {
    double *p = malloc(cells * sizeof *p);
    if (!p) { fprintf(stderr, "out of memory\n"); exit(1); }
    return p;
}

/* Cache blocking: take rows first..last from field C to field Cn, K steps later.
   A cell needs its neighbours one step earlier, and they need theirs. So the
   first step also updates K-1 extra rows on each side, the next step K-2, and so
   on; the last step updates exactly first..last. The neighbour blocks compute
   the extra rows too: this repeated work is the price for not having to wait.
   The fields in between live in two small private buffers (buf) that start at
   row first-K. Every cell is computed by new_value() as before: same bits.     */
static void k_steps(const double *C, double *Cn, const double *S, double *buf[2],
                    int n, int first, int last, int K, Coef a) {
    const long w = n + 2;
    for (int s = 0; s < K; s++) {
        const int extra = K - 1 - s;
        const int lo = (first - extra > 1) ? first - extra : 1;
        const int hi = (last + extra < n) ? last + extra : n;
        /* read C in the first step and write Cn in the last one, else a buffer */
        const double *from = (s == 0)     ? C  : buf[s % 2];
        double       *to   = (s == K - 1) ? Cn : buf[(s + 1) % 2];
        const long from0 = (s == 0)     ? 0 : first - K;  /* row at the start of from */
        const long to0   = (s == K - 1) ? 0 : first - K;  /* row at the start of to   */
        for (long j = lo; j <= hi; j++) {
            const double *restrict old = from + (j - from0) * w, *restrict src = S + j * w;
            double *restrict new = to + (j - to0) * w;
            for (long i = 1; i <= n; i++) new[i] = new_value(old, src, i, w, a);
            new[0] = C[j * w]; new[n + 1] = C[j * w + n + 1];  /* west, east boundary */
        }
        /* the next step also reads the south and north boundary rows */
        if (lo == 1) memcpy(to + (0 - to0) * w,     C,               w * sizeof *C);
        if (hi == n) memcpy(to + (n + 1 - to0) * w, C + (n + 1) * w, w * sizeof *C);
    }
}

int main(int argc, char **argv) {
    Options opt;
    if (!read_options(argc, argv, &opt, "--block")) { fprintf(stderr, USAGE, argv[0], "--block"); return 2; }
    const int n = opt.n;
    const Grid g = make_grid(n);
    const long w = n + 2;                         /* row length with ghost cells */
    const size_t N = (size_t)w * w;
    const int K = (opt.tune > 1) ? opt.tune : 1;  /* steps per block, 1 = no blocking */
    const int B = 2 * K;                          /* rows per block              */

    double *C    = malloc(N * sizeof *C);         /* field at the current step   */
    double *Cn   = malloc(N * sizeof *Cn);        /* field at the next step      */
    double *S    = calloc(N, sizeof *S);          /* emission rate of this hour  */
    double *peak = malloc(N * sizeof *peak);      /* 48-hour peak of each cell   */
    int    *exc  = calloc(N, sizeof *exc);        /* members whose peak > 250    */
    if (!C || !Cn || !S || !peak || !exc) { fprintf(stderr, "out of memory\n"); return 1; }
    FILE *f  = fopen(opt.out, "w");
    FILE *fh = opt.hotfile ? fopen(opt.hotfile, "w") : NULL;
    if (!f || (opt.hotfile && !fh)) { fprintf(stderr, "cannot write the output files\n"); return 1; }
    if (fh) fprintf(fh, "# m h rank i j x_km y_km C_ug_m3\n");

    Times t = {0};
    const double t_start = now();

    for (int m = 0; m < opt.M; m++) {
        double ta = now();
        #pragma omp parallel for schedule(static) default(none) shared(C, Cn, peak, N)
        for (size_t k = 0; k < N; k++) { C[k] = CBG; Cn[k] = CBG; peak[k] = 0.0; }
        t.init += now() - ta;

        for (int h = 0; h < opt.hours; h++) {
            /* 1. inputs of this hour: wind, source field, ghost ring of both grids.
               fill_source is asked for one row at a time, so rows can be shared out. */
            ta = now();
            const Coef a = make_coef(g, m, h);
            #pragma omp parallel for schedule(static) default(none) shared(S, n, w, g, h)
            for (int j = 1; j <= n; j++) fill_source(S + (j - 1) * w, n, 1, j, g.dx, h);
            set_ghosts(C, n, n, 1, 1, h);
            set_ghosts(Cn, n, n, 1, 1, h);
            double tb = now(); t.host += tb - ta;

            /* 2. the time steps. One parallel region for the whole hour. "from"
               and "to" are private pointers: every thread swaps its own pair.   */
            int swaps = 0;
            if (K == 1) {                           /* Phase 2: one step at a time */
            swaps = g.steps_per_hour;
            #pragma omp parallel default(none) shared(C, Cn, S, n, w, g) firstprivate(a)
            {
                double *from = C, *to = Cn;
                for (int s = 0; s < g.steps_per_hour; s++) {
                    #pragma omp for schedule(static)
                    for (int j = 1; j <= n; j++) {
                        const double *restrict old = from, *restrict src = S;
                        double *restrict new = to;
                        for (long k = j * w + 1; k <= j * w + n; k++)
                            new[k] = new_value(old, src, k, w, a);
                    }                               /* implicit barrier here */
                    double *tmp = from; from = to; to = tmp;
                }
            }
            } else {                                /* Phase 3: K steps at a time */
            swaps = (g.steps_per_hour + K - 1) / K;
            #pragma omp parallel default(none) shared(C, Cn, S, n, w, g, K, B) firstprivate(a)
            {
                double *from = C, *to = Cn, *buf[2];
                buf[0] = new_buffer((B + 2 * K) * w);   /* private to this thread */
                buf[1] = new_buffer((B + 2 * K) * w);
                for (int s = 0; s < g.steps_per_hour; s += K) {
                    const int left = g.steps_per_hour - s, now_K = (left < K) ? left : K;
                    #pragma omp for schedule(static)
                    for (int first = 1; first <= n; first += B) {
                        const int last = (first + B - 1 < n) ? first + B - 1 : n;
                        k_steps(from, to, S, buf, n, first, last, now_K, a);
                    }                               /* implicit barrier here */
                    double *tmp = from; from = to; to = tmp;
                }
                free(buf[0]); free(buf[1]);
            }
            }
            /* after an odd number of swaps the newest field is in Cn */
            if (swaps % 2) { double *tmp = C; C = Cn; Cn = tmp; }
            double tc = now(); t.stencil += tc - tb;

            /* 3. hourly statistics with array reductions, and the 48-hour peak.
               accum_stats (the instructor's function) handles one row at a time. */
            double dsum[NDIST] = {0}, dmax[NDIST] = {0}, expo = 0.0;
            long above[2] = {0}, border[2] = {0};
            #pragma omp parallel for schedule(static) default(none) shared(C, peak, n, w, g) \
                    reduction(+: dsum[:NDIST], expo, above[:2], border[:2]) \
                    reduction(max: dmax[:NDIST])
            for (int j = 1; j <= n; j++) {
                Stats row; stats_zero(&row);
                accum_stats(C + (j - 1) * w, n, 1, j, g.dx, &row);
                for (int d = 0; d < NDIST; d++) {
                    dsum[d] += row.dsum[d];
                    if (row.dmax[d] > dmax[d]) dmax[d] = row.dmax[d];
                }
                expo += row.expo;
                for (int q = 0; q < 2; q++) { above[q] += row.exc[q]; border[q] += row.border[q]; }
                for (long k = j * w + 1; k <= j * w + n; k++)
                    if (C[k] > peak[k]) peak[k] = C[k];
            }

            /* 4. top-20 hotspots: each thread keeps its own list, then the lists
               are merged one thread at a time.                                  */
            HotList top = {.count = 0};
            if (fh) {
                #pragma omp parallel default(none) shared(C, n, w, top)
                {
                    HotList mine = {.count = 0};
                    #pragma omp for schedule(static) nowait
                    for (int j = 1; j <= n; j++)
                        for (int i = 1; i <= n; i++) hot_add(&mine, (Hot){C[j * w + i], i, j});
                    #pragma omp critical
                    hot_merge(&top, &mine);
                }
            }
            double td = now(); t.reduce += td - tc;

            /* 5. output, by the main thread only, so the lines stay in order */
            Stats st;
            memcpy(st.dsum, dsum, sizeof dsum); memcpy(st.dmax, dmax, sizeof dmax);
            memcpy(st.exc, above, sizeof above); memcpy(st.border, border, sizeof border);
            st.expo = expo;
            write_stats(f, m, h + 1, &st, n, g.dx);
            if (fh) hot_write(fh, m, h + 1, &top, g.dx);
            t.output += now() - td;
        }

        /* after the last hour: count this member where its peak is above 250 */
        ta = now();
        #pragma omp parallel for schedule(static) default(none) shared(exc, peak, n, w)
        for (int j = 1; j <= n; j++)
            for (long k = j * w + 1; k <= j * w + n; k++) exc[k] += (peak[k] > TAU2);
        t.reduce += now() - ta;
    }

    double ta = now();
    long long prob_sum = 0;
    #pragma omp parallel for schedule(static) default(none) shared(exc, n, w) reduction(+: prob_sum)
    for (int j = 1; j <= n; j++)
        for (long k = j * w + 1; k <= j * w + n; k++) prob_sum += exc[k];
    fprintf(f, "# prob_sum %lld\n", prob_sum);
    fclose(f);
    if (fh) fclose(fh);
    if (opt.probfile) {
        static double cnt[KM * KM], hit[KM * KM];              /* start at zero */
        FILE *fp = fopen(opt.probfile, "w");
        if (!fp) { fprintf(stderr, "cannot write %s\n", opt.probfile); return 1; }
        probmap_add(cnt, hit, exc, n, n, 1, g.dx);
        probmap_write(fp, cnt, hit, opt.M);
        fclose(fp);
    }
    t.output += now() - ta;
    t.total = now() - t_start;
    print_timing("omp", omp_get_max_threads(), &opt, g, &t, prob_sum);

    free(C); free(Cn); free(S); free(peak); free(exc);
    return 0;
}
