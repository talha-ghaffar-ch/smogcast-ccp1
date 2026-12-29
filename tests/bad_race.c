/* bad_race.c -- WRONG ON PURPOSE. A control for tests/linux_checks.sh: all
   threads add to the same variable without a reduction, which is a data race.
   ThreadSanitizer must report it. */
#include <stdio.h>

int main(void) {
    double sum = 0.0;
    #pragma omp parallel for
    for (int i = 0; i < 100000; i++) sum += i;      /* missing: reduction(+: sum) */
    printf("sum = %.0f\n", sum);
    return 0;
}
