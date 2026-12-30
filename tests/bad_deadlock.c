/* bad_deadlock.c -- WRONG ON PURPOSE. A control for tests/linux_checks.sh: both
   ranks wait to receive before they send, so neither of them ever continues.
   SimGrid must report the deadlock. (smog_mpi avoids it with MPI_Sendrecv.) */
#include <mpi.h>

int main(int argc, char **argv) {
    int rank; double in = 0.0, out = 1.0;
    MPI_Init(&argc, &argv);
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    const int other = 1 - rank;                     /* run with exactly 2 ranks */
    MPI_Recv(&in, 1, MPI_DOUBLE, other, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
    MPI_Send(&out, 1, MPI_DOUBLE, other, 0, MPI_COMM_WORLD);
    MPI_Finalize();
    return 0;
}
