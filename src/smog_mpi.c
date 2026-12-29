/* smog_mpi.c -- SmogCast (CCP-1), MPI version, Phase 2 (A2.1).
   CC425 Parallel and Distributed Computing, Fall 2026.
   Team: Talha Ghaffar, Filzah Khan Niazi, Syeda Maria Rizvi.

   Idea: the grid is cut into horizontal blocks of rows, one block per rank.
     - Data ownership: a rank owns rows j0 .. j0+nloc-1 and is the only one that
       updates them. It stores them as local rows 1..nloc, plus two ghost rows
       (0 and nloc+1) that hold copies of the neighbours' edge rows.
     - Before every step the ghost rows are refreshed (halo exchange) with
       MPI_Sendrecv, which cannot deadlock: MPI does the send and the receive
       together, so no rank waits for another one to receive first.
     - The first and last rank have MPI_PROC_NULL as the missing neighbour, so
       their outer ghost row keeps the boundary value written by set_ghosts.
     - After every hour MPI_Allreduce combines the statistics of all ranks.
     - Only rank 0 writes files.

   Phase 3 (A3.2), communication/computation overlap, switched on with
   --overlap 1: start the halo messages, update the rows that need no halo while
   the messages travel, then wait for them and update the two edge rows.

   Usage:  mpiexec -n P smog_mpi n M out.txt [--hours H] [--hotspots FILE] [--probmap FILE] [--overlap 1] */
#include <mpi.h>
#include "smog_shared.h"

/* Stop every rank. Used for errors that make it pointless to continue. */
static void stop_all(const char *message) {
    fprintf(stderr, "smog_mpi: %s\n", message);
    MPI_Abort(MPI_COMM_WORLD, 1);
}

/* Send my edge rows to the neighbours and receive theirs into my ghost rows.
   Only the n interior cells of a row are sent; the stencil needs no corners. */
static void exchange_halos(double *C, int n, int nloc, int south, int north) {
    const long w = n + 2;
    double *ghost_south = C + 1,            *first = C + w + 1;
    double *ghost_north = C + (nloc + 1) * w + 1, *last  = C + nloc * w + 1;
    /* northward: my last row goes north, my south ghost row is filled */
    MPI_Sendrecv(last,  n, MPI_DOUBLE, north, 0, ghost_south, n, MPI_DOUBLE, south, 0,
                 MPI_COMM_WORLD, MPI_STATUS_IGNORE);
    /* southward: my first row goes south, my north ghost row is filled */
    MPI_Sendrecv(first, n, MPI_DOUBLE, south, 1, ghost_north, n, MPI_DOUBLE, north, 1,
                 MPI_COMM_WORLD, MPI_STATUS_IGNORE);
}

/* The same exchange without waiting: MPI_Waitall must follow before the ghost
   rows are read and before the edge rows are changed.                        */
static void start_halos(double *C, int n, int nloc, int south, int north, MPI_Request req[4]) {
    const long w = n + 2;
    MPI_Irecv(C + 1,                  n, MPI_DOUBLE, south, 0, MPI_COMM_WORLD, &req[0]);
    MPI_Irecv(C + (nloc + 1) * w + 1, n, MPI_DOUBLE, north, 1, MPI_COMM_WORLD, &req[1]);
    MPI_Isend(C + nloc * w + 1,       n, MPI_DOUBLE, north, 0, MPI_COMM_WORLD, &req[2]);
    MPI_Isend(C + w + 1,              n, MPI_DOUBLE, south, 1, MPI_COMM_WORLD, &req[3]);
}

/* One time step for my local rows first..last. */
static void update_rows(double *restrict new, const double *restrict old, const double *restrict src,
                        int n, long first, long last, Coef a) {
    const long w = n + 2;
    for (long j = first; j <= last; j++)
        for (long k = j * w + 1; k <= j * w + n; k++) new[k] = new_value(old, src, k, w, a);
}

int main(int argc, char **argv) {
    MPI_Init(&argc, &argv);
    int rank, P;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &P);

    Options opt;
    const int ok = read_options(argc, argv, &opt, "--overlap");
    if (!ok || P > opt.n) {                       /* every rank decides the same */
        if (rank == 0 && !ok) fprintf(stderr, USAGE, argv[0], "--overlap");
        if (rank == 0 && ok)  fprintf(stderr, "smog_mpi: %d ranks but only %d rows; "
                                              "every rank needs at least one row\n", P, opt.n);
        MPI_Finalize();
        return 2;
    }
    const int n = opt.n;
    const Grid g = make_grid(n);
    const long w = n + 2;

    /* rows of this rank: n / P each, and the first n % P ranks take one more */
    const int base = n / P, extra = n % P;
    const int nloc = base + (rank < extra ? 1 : 0);
    const int j0   = 1 + rank * base + (rank < extra ? rank : extra);
    const int south = (rank > 0)     ? rank - 1 : MPI_PROC_NULL;
    const int north = (rank < P - 1) ? rank + 1 : MPI_PROC_NULL;
    const size_t N = (size_t)w * (nloc + 2);      /* local cells incl. ghosts    */

    double *C    = malloc(N * sizeof *C);         /* field at the current step   */
    double *Cn   = malloc(N * sizeof *Cn);        /* field at the next step      */
    double *S    = calloc(N, sizeof *S);          /* emission rate of this hour  */
    double *peak = malloc(N * sizeof *peak);      /* 48-hour peak of each cell   */
    int    *exc  = calloc(N, sizeof *exc);        /* members whose peak > 250    */
    HotList *lists = malloc(P * sizeof *lists);   /* used on rank 0 only         */
    if (!C || !Cn || !S || !peak || !exc || !lists) stop_all("out of memory");
    FILE *f = NULL, *fh = NULL;
    if (rank == 0) {
        f = fopen(opt.out, "w");
        if (opt.hotfile) fh = fopen(opt.hotfile, "w");
        if (!f || (opt.hotfile && !fh)) stop_all("cannot write the output files");
        if (fh) fprintf(fh, "# m h rank i j x_km y_km C_ug_m3\n");
    }

    Times t = {0};                                /* rank 0 reports its own times */
    MPI_Barrier(MPI_COMM_WORLD);
    const double t_start = MPI_Wtime();

    for (int m = 0; m < opt.M; m++) {
        double ta = MPI_Wtime();
        for (size_t k = 0; k < N; k++) { C[k] = CBG; Cn[k] = CBG; peak[k] = 0.0; }
        t.init += MPI_Wtime() - ta;

        for (int h = 0; h < opt.hours; h++) {
            /* 1. inputs of this hour, for my rows only */
            ta = MPI_Wtime();
            const Coef a = make_coef(g, m, h);
            fill_source(S, n, nloc, j0, g.dx, h);
            set_ghosts(C,  n, nloc, rank == 0, rank == P - 1, h);
            set_ghosts(Cn, n, nloc, rank == 0, rank == P - 1, h);
            double tb = MPI_Wtime(); t.host += tb - ta;

            /* 2. the time steps: exchange halos, update my rows, swap */
            double halo = 0.0;
            for (int s = 0; s < g.steps_per_hour; s++) {
                double t0 = MPI_Wtime();
                if (!opt.tune) {                    /* Phase 2: halos first */
                    exchange_halos(C, n, nloc, south, north);
                    halo += MPI_Wtime() - t0;
                    update_rows(Cn, C, S, n, 1, nloc, a);
                } else {                            /* Phase 3: overlap */
                    MPI_Request req[4]; MPI_Status done[4];
                    start_halos(C, n, nloc, south, north, req);
                    halo += MPI_Wtime() - t0;
                    update_rows(Cn, C, S, n, 2, nloc - 1, a);     /* need no halo */
                    t0 = MPI_Wtime();
                    MPI_Waitall(4, req, done);
                    halo += MPI_Wtime() - t0;
                    update_rows(Cn, C, S, n, 1, 1, a);            /* the edge rows */
                    if (nloc > 1) update_rows(Cn, C, S, n, nloc, nloc, a);
                }
                double *tmp = C; C = Cn; Cn = tmp;
            }
            double tc = MPI_Wtime(); t.halo += halo; t.stencil += tc - tb - halo;

            /* 3. hourly statistics: my rows first, then all ranks together */
            Stats st; stats_zero(&st);
            accum_stats(C, n, nloc, j0, g.dx, &st);
            MPI_Allreduce(MPI_IN_PLACE, st.dsum,   NDIST, MPI_DOUBLE, MPI_SUM, MPI_COMM_WORLD);
            MPI_Allreduce(MPI_IN_PLACE, st.dmax,   NDIST, MPI_DOUBLE, MPI_MAX, MPI_COMM_WORLD);
            MPI_Allreduce(MPI_IN_PLACE, &st.expo,  1,     MPI_DOUBLE, MPI_SUM, MPI_COMM_WORLD);
            MPI_Allreduce(MPI_IN_PLACE, st.exc,    2,     MPI_LONG,   MPI_SUM, MPI_COMM_WORLD);
            MPI_Allreduce(MPI_IN_PLACE, st.border, 2,     MPI_LONG,   MPI_SUM, MPI_COMM_WORLD);
            for (long j = 1; j <= nloc; j++)
                for (long k = j * w + 1; k <= j * w + n; k++)
                    if (C[k] > peak[k]) peak[k] = C[k];

            /* 4. top-20 hotspots: every rank finds its own 20, rank 0 merges them */
            HotList top = {.count = 0};
            if (opt.hotfile) {
                HotList mine = {.count = 0};
                for (int jl = 1; jl <= nloc; jl++)
                    for (int i = 1; i <= n; i++)
                        hot_add(&mine, (Hot){C[jl * w + i], i, j0 + jl - 1});
                MPI_Gather(&mine, sizeof mine, MPI_BYTE, lists, sizeof mine, MPI_BYTE, 0, MPI_COMM_WORLD);
                if (rank == 0) for (int r = 0; r < P; r++) hot_merge(&top, &lists[r]);
            }
            double td = MPI_Wtime(); t.reduce += td - tc;

            /* 5. output by rank 0 */
            if (rank == 0) write_stats(f, m, h + 1, &st, n, g.dx);
            if (fh) hot_write(fh, m, h + 1, &top, g.dx);
            t.output += MPI_Wtime() - td;
        }

        /* after the last hour: count this member where its peak is above 250 */
        ta = MPI_Wtime();
        for (long j = 1; j <= nloc; j++)
            for (long k = j * w + 1; k <= j * w + n; k++) exc[k] += (peak[k] > TAU2);
        t.reduce += MPI_Wtime() - ta;
    }

    double ta = MPI_Wtime();
    long long prob_sum = 0;
    for (long j = 1; j <= nloc; j++)
        for (long k = j * w + 1; k <= j * w + n; k++) prob_sum += exc[k];
    MPI_Allreduce(MPI_IN_PLACE, &prob_sum, 1, MPI_LONG_LONG, MPI_SUM, MPI_COMM_WORLD);
    if (rank == 0) { fprintf(f, "# prob_sum %lld\n", prob_sum); fclose(f); }
    if (fh) fclose(fh);
    if (opt.probfile) {
        static double map[2][KM * KM];             /* [0] cells, [1] exceedances */
        probmap_add(map[0], map[1], exc, n, nloc, j0, g.dx);
        MPI_Allreduce(MPI_IN_PLACE, map, 2 * KM * KM, MPI_DOUBLE, MPI_SUM, MPI_COMM_WORLD);
        if (rank == 0) {
            FILE *fp = fopen(opt.probfile, "w");
            if (!fp) stop_all("cannot write the probability map");
            probmap_write(fp, map[0], map[1], opt.M);
            fclose(fp);
        }
    }
    t.output += MPI_Wtime() - ta;
    MPI_Barrier(MPI_COMM_WORLD);                   /* the slowest rank counts     */
    t.total = MPI_Wtime() - t_start;
    if (rank == 0) print_timing("mpi", P, &opt, g, &t, prob_sum);

    free(C); free(Cn); free(S); free(peak); free(exc); free(lists);
    MPI_Finalize();
    return 0;
}
