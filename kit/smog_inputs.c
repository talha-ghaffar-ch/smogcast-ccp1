/* smog_inputs.c -- write the SmogCast synthetic inputs to CSV files, v1.1.
   The solver does not need these files: smog_common.h computes every input
   itself. They are for inspecting and plotting the data.

   Build: gcc -O2 -std=c11 -o smog_inputs smog_inputs.c -lm
   Usage: smog_inputs n outdir [hour ...]      e.g. smog_inputs 120 inputs_S 0 6 12 18

   Writes, in outdir (which must exist):
     wind.csv            member,hour,u_m_s,v_m_s          (members 0..31, hours 0..47)
     east_inflow.csv     hour,C_east_ug_m3                (hours 0..47)
     grid.csv            n,dx_m,dt_s,steps_per_hour
     district_n<n>.csv   n x n integers 0..8
     population_n<n>.csv n x n relative weights
     emission_n<n>_hHH.csv  n x n, ug m^-3 s^-1, one file per hour given
   Grid CSVs: line 1 is j = 1 (southernmost row), column 1 is i = 1 (westernmost). */
#include "smog_common.h"

static FILE *open_csv(const char *dir, const char *name) {
    char p[1024]; snprintf(p, sizeof p, "%s/%s", dir, name);
    FILE *f = fopen(p, "w");
    if (!f) { fprintf(stderr, "cannot write %s (does the folder exist?)\n", p); exit(1); }
    return f;
}

static void write_grid(const char *dir, const char *name, int n, double dx, int what, int h) {
    FILE *f = open_csv(dir, name);
    for (int j = 1; j <= n; j++) {
        for (int i = 1; i <= n; i++) {
            double x = (i - 0.5) * dx, y = (j - 0.5) * dx;
            if (what == 0) fprintf(f, "%d", district(i, j, n));
            else if (what == 1) fprintf(f, "%.17g", population(x, y));
            else fprintf(f, "%.17g", emission(x, y, h));
            fputc(i < n ? ',' : '\n', f);
        }
    }
    fclose(f);
}

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: smog_inputs n outdir [hour ...]\n"); return 2; }
    int n = atoi(argv[1]); const char *dir = argv[2];
    Grid g = make_grid(n);
    char name[128];

    FILE *f = open_csv(dir, "wind.csv");
    fprintf(f, "member,hour,u_m_s,v_m_s\n");
    for (int m = 0; m < 32; m++)
        for (int h = 0; h < HOURS; h++) { double u, v; wind(m, h, &u, &v); fprintf(f, "%d,%d,%.17g,%.17g\n", m, h, u, v); }
    fclose(f);

    f = open_csv(dir, "east_inflow.csv");
    fprintf(f, "hour,C_east_ug_m3\n");
    for (int h = 0; h < HOURS; h++) fprintf(f, "%d,%.17g\n", h, east_inflow(h));
    fclose(f);

    f = open_csv(dir, "grid.csv");
    fprintf(f, "n,dx_m,dt_s,steps_per_hour\n%d,%.17g,%.17g,%d\n", n, g.dx, g.dt, g.steps_per_hour);
    fclose(f);

    snprintf(name, sizeof name, "district_n%d.csv", n);   write_grid(dir, name, n, g.dx, 0, 0);
    snprintf(name, sizeof name, "population_n%d.csv", n); write_grid(dir, name, n, g.dx, 1, 0);
    for (int a = 3; a < argc; a++) {
        int h = atoi(argv[a]);
        if (h < 0 || h >= HOURS) { fprintf(stderr, "hour %d out of range 0..47\n", h); return 2; }
        snprintf(name, sizeof name, "emission_n%d_h%02d.csv", n, h); write_grid(dir, name, n, g.dx, 2, h);
    }
    printf("inputs for n = %d written to %s\n", n, dir);
    return 0;
}
