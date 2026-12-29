/* probe.c -- two limits of this computer that the Phase 3 diagnosis needs (A3.1).
   For 1, 2, 4, 6 and 12 threads it measures
     1. memory speed: the triad a = b + s*c on arrays of the size of tier XL,
        which do not fit in the cache. Like one time step, it reads two arrays
        and writes one: 32 bytes per element, because the processor also reads
        a cache line before it writes it.
     2. waiting time: the cost of one OpenMP barrier.
   Usage: probe                                                              */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <omp.h>
#define N ((long)2402 * 2402)
#define TRIADS 20
#define BARRIERS 5000

static double now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}

int main(void) {
    const int counts[] = {1, 2, 4, 6, 12};
    double *a = malloc(N * sizeof *a), *b = malloc(N * sizeof *b), *c = malloc(N * sizeof *c);
    if (!a || !b || !c) { fprintf(stderr, "out of memory\n"); return 1; }
    for (long k = 0; k < N; k++) { a[k] = 0.0; b[k] = 1.0; c[k] = 2.0; }
    printf("threads,triad_GB_per_s,barrier_us\n");
    for (int q = 0; q < 5; q++) {
        omp_set_num_threads(counts[q]);
        double triad = 1e30, barrier = 1e30;
        for (int rep = 0; rep < 5; rep++) {                 /* best of five */
            double t0 = now();
            for (int r = 0; r < TRIADS; r++) {
                #pragma omp parallel for schedule(static)
                for (long k = 0; k < N; k++) a[k] = b[k] + 1e-9 * r * c[k];
            }
            double t1 = now();
            #pragma omp parallel
            for (int r = 0; r < BARRIERS; r++) {
                #pragma omp barrier
            }
            double t2 = now();
            if (t1 - t0 < triad) triad = t1 - t0;
            if (t2 - t1 < barrier) barrier = t2 - t1;
        }
        printf("%d,%.1f,%.2f\n", counts[q], 32.0 * N * TRIADS / triad / 1e9, 1e6 * barrier / BARRIERS);
    }
    if (a[N / 2] == 42.0) printf("#\n");                    /* keeps the triad alive */
    free(a); free(b); free(c);
    return 0;
}
