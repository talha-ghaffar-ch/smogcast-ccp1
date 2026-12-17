/* bwbench.c -- single-core memory-bandwidth probe for the Phase 1 model.

   The stencil step streams through three arrays per cell: it reads C and S
   and writes Cn. The triad a[k] = b[k] + s * c[k] has exactly that memory
   pattern (two streams read, one written) with almost no arithmetic, so its
   time per element is the fastest any stencil step on the same three arrays
   can go on one core: the memory floor of the model.

   For each tier the arrays have the tier's field size, (n + 2)^2 doubles, so
   the probe sees the same cache level as the solver does (L2, L3 or DRAM).
   Usage: bwbench            prints one line per size                       */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + 1e-9 * (double)t.tv_nsec;
}

static void triad(double *restrict a, const double *restrict b,
                  const double *restrict c, double s, size_t N) {
    for (size_t k = 0; k < N; k++) a[k] = b[k] + s * c[k];
}

int main(void) {
    const int    ns[]   = {120, 480, 1200, 2400, 8000};
    const char  *name[] = {"S", "M", "L", "XL", "big"};
    printf("# tier n elements MB_3arrays ns_per_elem GBps_24B GBps_32B\n");
    for (int t = 0; t < 5; t++) {
        size_t N = (size_t)(ns[t] + 2) * (ns[t] + 2);
        double *a = malloc(N * sizeof *a), *b = malloc(N * sizeof *b), *c = malloc(N * sizeof *c);
        if (!a || !b || !c) { fprintf(stderr, "out of memory\n"); return 1; }
        for (size_t k = 0; k < N; k++) { a[k] = 0.0; b[k] = 1.0; c[k] = 2.0; }
        int reps = (int)(4e8 / (double)N); if (reps < 3) reps = 3;   /* ~0.3 s */
        double best = 1e30, sink = 0.0;
        for (int r = 0; r < 5; r++) {               /* best of five timed runs */
            double t0 = now();
            for (int q = 0; q < reps; q++) { triad(a, b, c, 1e-9 * q, N); sink += a[q % N]; }
            double dt = (now() - t0) / reps;
            if (dt < best) best = dt;
        }
        double ns_el = 1e9 * best / (double)N;
        printf("%s %d %zu %.2f %.4f %.2f %.2f\n", name[t], ns[t], N, 24.0 * N / 1e6,
               ns_el, 24.0 / ns_el, 32.0 / ns_el);
        if (sink == 42.0) printf("#\n");            /* keeps the loop alive */
        free(a); free(b); free(c);
    }
    return 0;
}
