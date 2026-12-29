#!/usr/bin/env bash
# linux_checks.sh -- race check of the OpenMP version and deadlock check of the
# MPI version (A2.2). The two tools exist for Linux only, so this part runs on
# our Kali Linux laptop. It needs no GPU and nothing else from the project.
#
# Usage, from the repository root:   bash tests/linux_checks.sh
# It asks for the sudo password once, to install the packages.
# Result: results/phase2/linux_checks.txt
#
#   1. ThreadSanitizer + Archer: watches every memory access of all threads and
#      reports two threads that use the same address without synchronisation.
#   2. MUST: watches every MPI call of all ranks and reports deadlocks, wrong
#      arguments and lost messages.
# Each tool also gets a tiny program with a known mistake. It must report that
# mistake; otherwise its clean result for our program would prove nothing.
set -u
cd "$(dirname "$0")/.."
WORK=$PWD/build/linux
OUT=$PWD/results/phase2/linux_checks.txt
MUST=MUST-v1.11.2
MUST_SHA256=934d41dcf379df65c68853646344736a85d58ecc93e8fc4fe9c4077b2eca9ccb
mkdir -p "$WORK" results/phase2
FAILED=0
say()    { echo "$*" | tee -a "$OUT"; }
result() { if [ "$1" = yes ]; then say "PASS  $2"; else say "FAIL  $2"; FAILED=1; fi; }

echo "== installing packages"
sudo apt-get update -qq
sudo apt-get install -y -qq clang libomp-dev gcc g++ make cmake python3 wget \
     libxml2-dev openmpi-bin libopenmpi-dev || exit 1

: > "$OUT"
say "Linux checks, $(date '+%d %B %Y'), $(. /etc/os-release; echo "$PRETTY_NAME"), $(nproc) CPU threads"

# ---- 1. OpenMP: data races ----------------------------------------------------
say ""; say "== 1. OpenMP race check: ThreadSanitizer + Archer, $(clang --version | head -n 1)"
TSAN="clang -std=c11 -Ikit -g -O1 -fopenmp -fsanitize=thread"
$TSAN -o "$WORK/omp_tsan"  src/smog_omp.c     -lm || exit 1
$TSAN -o "$WORK/bad_race"  tests/bad_race.c   -lm || exit 1
# Archer tells ThreadSanitizer about OpenMP's barriers and locks
ARCHER=$(find /usr/lib/llvm-* -name libarcher.so 2>/dev/null | sort -V | tail -n 1)
export OMP_TOOL_LIBRARIES=$ARCHER ARCHER_OPTIONS=verbose=1
export TSAN_OPTIONS="ignore_noninstrumented_modules=1 exitcode=66"
races() { grep -c "WARNING: ThreadSanitizer: data race" "$1"; }

OMP_NUM_THREADS=4 "$WORK/bad_race" > "$WORK/bad_race.log" 2>&1
grep -q "Archer detected" "$WORK/bad_race.log" && say "Archer is active" || say "Archer is NOT active"
n=$(races "$WORK/bad_race.log")
[ "$n" -gt 0 ] && ok=yes || ok=no
result $ok "control: the program with a known race is reported ($n reports)"
for t in 4 7; do for k in 0 6; do          # k = 6: the cache blocking of Phase 3
    log=$WORK/omp_${t}_$k.log
    OMP_NUM_THREADS=$t "$WORK/omp_tsan" 120 2 "$WORK/omp_$t.txt" --hours 6 \
        --hotspots "$WORK/h.txt" --probmap "$WORK/p.csv" --block $k > "$log" 2>&1
    code=$?; n=$(races "$log")
    [ $code -eq 0 ] && [ "$n" -eq 0 ] && ok=yes || ok=no
    result $ok "smog_omp --block $k, tier S, 2 members, 6 hours, $t threads: $n races, exit code $code"
done; done
unset OMP_TOOL_LIBRARIES ARCHER_OPTIONS TSAN_OPTIONS

# ---- 2. MPI: deadlocks ----------------------------------------------------------
say ""; say "== 2. MPI deadlock check: $MUST, $(mpicc --version | head -n 1), $(mpiexec --version | head -n 1)"
if [ ! -x "$WORK/must/bin/mustrun" ]; then
    echo "building MUST, only the first time (this can take several minutes)"
    ( cd "$WORK" \
      && wget -q "https://hpc.rwth-aachen.de/must/files/$MUST.tar.gz" \
      && echo "$MUST_SHA256  $MUST.tar.gz" | sha256sum -c - \
      && tar xzf "$MUST.tar.gz" \
      && cmake -S "$MUST" -B must_build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$WORK/must" \
      && cmake --build must_build -j "$(nproc)" --target install \
    ) > "$WORK/must_build.log" 2>&1
fi
if [ ! -x "$WORK/must/bin/mustrun" ]; then
    result no "MUST could not be built; the end of build/linux/must_build.log says:"
    tail -n 15 "$WORK/must_build.log" | tee -a "$OUT"
else
    export OMPI_MCA_rmaps_base_oversubscribe=1 PRTE_MCA_rmaps_default_mapping_policy=:oversubscribe
    mpicc -std=c11 -Ikit -g -O1 -o "$WORK/mpi_must"     src/smog_mpi.c       -lm || exit 1
    mpicc -std=c11 -g -O1       -o "$WORK/bad_deadlock" tests/bad_deadlock.c     || exit 1
    must() {    # must <name> <ranks> <program and arguments>
        mkdir -p "$WORK/$1" && ( cd "$WORK/$1" && rm -f MUST_Output.html \
            && timeout 600 "$WORK/must/bin/mustrun" -np "$2" "${@:3}" > run.log 2>&1 )
    }
    must bad_deadlock 2 "$WORK/bad_deadlock"
    grep -qi "deadlock" "$WORK/bad_deadlock/MUST_Output.html" 2>/dev/null && ok=yes || ok=no
    result $ok "control: the program with a known deadlock is reported"
    for p in 2 4 7; do for k in 0 1; do    # k = 1: the halo overlap of Phase 3
        must mpi_${p}_$k $p "$WORK/mpi_must" 120 1 "$WORK/mpi_$p.txt" --hours 2 \
            --hotspots "$WORK/h.txt" --probmap "$WORK/p.csv" --overlap $k
        html=$WORK/mpi_${p}_$k/MUST_Output.html
        grep -qi "no MPI usage errors" "$html" 2>/dev/null && ok=yes || ok=no
        result $ok "smog_mpi --overlap $k, tier S, 1 member, 2 hours, $p ranks: MUST reports no deadlock and no MPI error"
        [ $ok = no ] && { sed 's/<[^>]*>/ /g' "$html" 2>/dev/null | grep -iE "error|warning" | head -n 5
                          tail -n 5 "$WORK/mpi_${p}_$k/run.log"; } | tee -a "$OUT"
    done; done
fi

say ""
[ $FAILED -eq 0 ] && say "ALL LINUX CHECKS PASSED" || say "SOME LINUX CHECKS FAILED"
echo "Result file: results/phase2/linux_checks.txt"
exit $FAILED
