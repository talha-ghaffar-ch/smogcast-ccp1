/* smog_cuda.cu -- SmogCast (CCP-1), CUDA version, Phase 2 (A2.1).
   CC425 Parallel and Distributed Computing, Fall 2026.
   Team: Talha Ghaffar, Filzah Khan Niazi, Syeda Maria Rizvi.

   Idea: the fields live on the GPU for the whole run; the CPU only steers.
     - step_kernel: one thread per cell, in 2D blocks of 32 x 8 threads. The 32
       lies along x because neighbouring cells in x are neighbours in memory.
     - The CPU swaps the two device pointers between steps. Kernels of one
       stream run one after another, so step s is finished before s+1 starts.
     - stats_kernel: one block of 256 threads per row. The block reduces its row
       in shared memory (block-level reduction); the CPU then adds up the n row
       results, always in the same order, so the sums are reproducible.
     - Copied to the GPU: the source field once per hour. Copied back: the row
       results (and the hotspot lists) once per hour, never the field itself.
     - Every CUDA call is checked; an error stops the program with a message.
     - The build uses --fmad=false: the GPU then rounds every operation exactly
       like the CPU, so every cell gets the same bits as in the serial version.

   Phase 3 (A3.2), transfer minimisation, switched on with --keepsource 1: the
   source field depends on the hour, not on the member. So the CPU computes the
   field of each hour once, for the first member, and all of them stay on the GPU
   for the other members.

   Usage:  smog_cuda n M out.txt [--hours H] [--hotspots FILE] [--probmap FILE] [--keepsource 1] */
#define _CRT_SECURE_NO_WARNINGS               /* Microsoft: allow fopen         */
#include <chrono>
#include "smog_shared.h"

#define BX 32                                 /* step block: 32 x 8 threads     */
#define BY 8
#define THREADS 256                           /* threads per block, 1D kernels  */

/* ---- error check around every CUDA call ------------------------------------ */
#define CHECK(call) check((call), #call, __LINE__)
static void check(cudaError_t err, const char *call, int line) {
    if (err == cudaSuccess) return;
    fprintf(stderr, "smog_cuda: line %d: %s failed: %s\n", line, call, cudaGetErrorString(err));
    exit(1);
}
static double seconds(void) {
    using namespace std::chrono;
    return duration<double>(steady_clock::now().time_since_epoch()).count();
}

/* ---- one time step ------------------------------------------------------------ */
__global__ void step_kernel(double *Cn, const double *C, const double *S, int n, Coef a) {
    const int i = blockIdx.x * BX + threadIdx.x + 1;
    const int j = blockIdx.y * BY + threadIdx.y + 1;
    if (i > n || j > n) return;               /* the last blocks may stick out  */
    const long w = n + 2;
    Cn[j * w + i] = new_value(C, S, j * w + i, w, a);
}

/* ---- boundary values of one hour (the corners are never read) --------------- */
__global__ void ghost_kernel(double *C, int n, double east) {
    const long t = (long)blockIdx.x * THREADS + threadIdx.x + 1, w = n + 2;
    if (t > n) return;
    C[t] = CBG;                               /* south */
    C[(n + 1) * w + t] = CBG;                 /* north */
    C[t * w] = CBG;                           /* west  */
    C[t * w + n + 1] = east;                  /* east  */
}

/* ---- hourly statistics of one row, and the 48-hour peak ---------------------- */
/* A row crosses three districts: west, centre and east. */
struct RowStats { double dsum[3], dmax[3], expo; int above[2], border[2]; };

__device__ static void row_add(RowStats *a, const RowStats *b) {
    for (int d = 0; d < 3; d++) {
        a->dsum[d] += b->dsum[d];
        if (b->dmax[d] > a->dmax[d]) a->dmax[d] = b->dmax[d];
    }
    a->expo += b->expo;
    for (int q = 0; q < 2; q++) { a->above[q] += b->above[q]; a->border[q] += b->border[q]; }
}
__global__ void stats_kernel(const double *C, const double *pop, double *peak,
                             RowStats *out, int n) {
    __shared__ RowStats part[THREADS];
    const int tid = threadIdx.x;
    const long w = n + 2, row = (blockIdx.x + 1) * w;
    /* every thread adds up its share of the row: cells tid+1, tid+257, ... */
    RowStats r = {};
    for (int i = tid + 1; i <= n; i += THREADS) {
        const double c = C[row + i];
        const int d = (i - 1) * 3 / n;        /* same rule as district()        */
        r.dsum[d] += c;
        if (c > r.dmax[d]) r.dmax[d] = c;
        r.expo += pop[row + i] * c;
        r.above[0]  += (c > TAU1);              r.above[1]  += (c > TAU2);
        r.border[0] += (fabs(c - TAU1) < BAND); r.border[1] += (fabs(c - TAU2) < BAND);
        if (c > peak[row + i]) peak[row + i] = c;
    }
    part[tid] = r;
    /* tree reduction: 256 partial results become 128, 64, ... 1 */
    for (int half = THREADS / 2; half > 0; half /= 2) {
        __syncthreads();                      /* wait until the round before is done */
        if (tid < half) row_add(&part[tid], &part[tid + half]);
    }
    if (tid == 0) out[blockIdx.x] = part[0];
}

/* ---- top-20 of every row: one thread per row ---------------------------------- */
__global__ void hot_kernel(const double *C, HotList *out, int n) {
    const int j = blockIdx.x * THREADS + threadIdx.x + 1;
    if (j > n) return;
    const long w = n + 2;
    HotList mine; mine.count = 0;
    for (int i = 1; i <= n; i++) { Hot x = {C[j * w + i], i, j}; hot_add(&mine, x); }
    out[j - 1] = mine;
}

/* ---- after the last hour: count the member where its peak is above 250 -------- */
__global__ void exceed_kernel(int *exc, const double *peak, int n) {
    const int i = blockIdx.x * BX + threadIdx.x + 1;
    const int j = blockIdx.y * BY + threadIdx.y + 1;
    if (i > n || j > n) return;
    const long k = j * (long)(n + 2) + i;
    exc[k] += (peak[k] > TAU2);
}

int main(int argc, char **argv) {
    Options opt;
    if (!read_options(argc, argv, &opt, "--keepsource")) { fprintf(stderr, USAGE, argv[0], "--keepsource"); return 2; }
    const int n = opt.n;
    const Grid g = make_grid(n);
    const long w = n + 2;
    const size_t N = (size_t)w * w, bytes = N * sizeof(double);

    cudaDeviceProp gpu;
    CHECK(cudaGetDeviceProperties(&gpu, 0));
    fprintf(stderr, "GPU: %s\n", gpu.name);

    /* device memory: the fields stay here until the end of the run */
    const int kept = opt.tune ? opt.hours : 1;          /* source fields to keep */
    double *C, *Cn, *Skept, *peak, *pop; int *exc; RowStats *rows; HotList *lists;
    CHECK(cudaMalloc(&C, bytes));     CHECK(cudaMalloc(&Cn, bytes));
    CHECK(cudaMalloc(&Skept, kept * bytes)); CHECK(cudaMalloc(&peak, bytes));
    CHECK(cudaMalloc(&pop, bytes));   CHECK(cudaMalloc(&exc, N * sizeof(int)));
    CHECK(cudaMalloc(&rows, n * sizeof(RowStats)));
    CHECK(cudaMalloc(&lists, n * sizeof(HotList)));

    /* host memory: only the inputs and the small results */
    double *hS = (double *)calloc(N, sizeof(double));       /* source field     */
    double *hB = (double *)malloc(bytes);                   /* clean start field */
    int *hexc = (int *)malloc(N * sizeof(int));
    RowStats *hrows = (RowStats *)malloc(n * sizeof(RowStats));
    HotList *hlists = (HotList *)malloc(n * sizeof(HotList));
    if (!hS || !hB || !hexc || !hrows || !hlists) { fprintf(stderr, "out of memory\n"); return 1; }
    FILE *f  = fopen(opt.out, "w");
    FILE *fh = opt.hotfile ? fopen(opt.hotfile, "w") : NULL;
    if (!f || (opt.hotfile && !fh)) { fprintf(stderr, "cannot write the output files\n"); return 1; }
    if (fh) fprintf(fh, "# m h rank i j x_km y_km C_ug_m3\n");

    const dim3 step_grid((n + BX - 1) / BX, (n + BY - 1) / BY), step_block(BX, BY);
    const int line_grid = (n + THREADS - 1) / THREADS;      /* one thread per row */

    Times t = {};
    const double t_start = seconds();

    /* the population weights never change: compute them on the CPU, copy once */
    for (int j = 1; j <= n; j++)
        for (int i = 1; i <= n; i++) hB[j * w + i] = population((i - 0.5) * g.dx, (j - 0.5) * g.dx);
    CHECK(cudaMemcpy(pop, hB, bytes, cudaMemcpyHostToDevice));
    CHECK(cudaMemset(exc, 0, N * sizeof(int)));
    for (size_t k = 0; k < N; k++) hB[k] = CBG;
    t.init = seconds() - t_start;

    for (int m = 0; m < opt.M; m++) {
        double ta = seconds();
        CHECK(cudaMemcpy(C,  hB, bytes, cudaMemcpyHostToDevice));
        CHECK(cudaMemcpy(Cn, hB, bytes, cudaMemcpyHostToDevice));
        CHECK(cudaMemset(peak, 0, bytes));                  /* all bits 0 = 0.0 */
        t.init += seconds() - ta;

        for (int h = 0; h < opt.hours; h++) {
            /* 1. inputs of this hour: source field on the CPU, then to the GPU */
            ta = seconds();
            const Coef a = make_coef(g, m, h);
            double *S = opt.tune ? Skept + h * N : Skept;    /* where hour h lies */
            if (m == 0 || !opt.tune) {
                fill_source(hS, n, n, 1, g.dx, h);
                double t0 = seconds();
                CHECK(cudaMemcpy(S, hS, bytes, cudaMemcpyHostToDevice));
                t.copy += seconds() - t0;
            }
            ghost_kernel<<<line_grid, THREADS>>>(C,  n, east_inflow(h));
            ghost_kernel<<<line_grid, THREADS>>>(Cn, n, east_inflow(h));
            CHECK(cudaGetLastError());
            CHECK(cudaDeviceSynchronize());
            double tb = seconds(); t.host += tb - ta;

            /* 2. the time steps */
            for (int s = 0; s < g.steps_per_hour; s++) {
                step_kernel<<<step_grid, step_block>>>(Cn, C, S, n, a);
                CHECK(cudaGetLastError());
                double *tmp = C; C = Cn; Cn = tmp;
            }
            CHECK(cudaDeviceSynchronize());
            double tc = seconds(); t.stencil += tc - tb;

            /* 3. statistics: reduced per row on the GPU, then added up here */
            stats_kernel<<<n, THREADS>>>(C, pop, peak, rows, n);
            CHECK(cudaGetLastError());
            CHECK(cudaMemcpy(hrows, rows, n * sizeof(RowStats), cudaMemcpyDeviceToHost));
            Stats st; stats_zero(&st);
            for (int j = 1; j <= n; j++) {
                const RowStats *r = &hrows[j - 1];
                const int d0 = district(1, j, n);           /* west district of the row */
                for (int d = 0; d < 3; d++) {
                    st.dsum[d0 + d] += r->dsum[d];
                    if (r->dmax[d] > st.dmax[d0 + d]) st.dmax[d0 + d] = r->dmax[d];
                }
                st.expo += r->expo;
                for (int q = 0; q < 2; q++) { st.exc[q] += r->above[q]; st.border[q] += r->border[q]; }
            }

            /* 4. top-20 hotspots: 20 candidates per row, merged here */
            HotList top; top.count = 0;
            if (fh) {
                hot_kernel<<<line_grid, THREADS>>>(C, lists, n);
                CHECK(cudaGetLastError());
                CHECK(cudaMemcpy(hlists, lists, n * sizeof(HotList), cudaMemcpyDeviceToHost));
                for (int j = 0; j < n; j++) hot_merge(&top, &hlists[j]);
            }
            double td = seconds(); t.reduce += td - tc;

            /* 5. output */
            write_stats(f, m, h + 1, &st, n, g.dx);
            if (fh) hot_write(fh, m, h + 1, &top, g.dx);
            t.output += seconds() - td;
        }
        exceed_kernel<<<step_grid, step_block>>>(exc, peak, n);
        CHECK(cudaGetLastError());
    }

    double ta = seconds();
    CHECK(cudaMemcpy(hexc, exc, N * sizeof(int), cudaMemcpyDeviceToHost));
    long long prob_sum = 0;
    for (long j = 1; j <= n; j++)
        for (long i = 1; i <= n; i++) prob_sum += hexc[j * w + i];
    fprintf(f, "# prob_sum %lld\n", prob_sum);
    fclose(f);
    if (fh) fclose(fh);
    if (opt.probfile) {
        static double cnt[KM * KM], hit[KM * KM];           /* start at zero    */
        FILE *fp = fopen(opt.probfile, "w");
        if (!fp) { fprintf(stderr, "cannot write %s\n", opt.probfile); return 1; }
        probmap_add(cnt, hit, hexc, n, n, 1, g.dx);
        probmap_write(fp, cnt, hit, opt.M);
        fclose(fp);
    }
    t.output += seconds() - ta;
    t.total = seconds() - t_start;
    print_timing("cuda", 1, &opt, g, &t, prob_sum);

    CHECK(cudaFree(C));    CHECK(cudaFree(Cn));   CHECK(cudaFree(Skept));
    CHECK(cudaFree(peak)); CHECK(cudaFree(pop));  CHECK(cudaFree(exc));
    CHECK(cudaFree(rows)); CHECK(cudaFree(lists));
    free(hS); free(hB); free(hexc); free(hrows); free(hlists);
    return 0;
}
