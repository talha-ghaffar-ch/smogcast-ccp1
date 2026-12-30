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
#   2. SimGrid: runs all processes of the MPI program inside one simulator. It
#      reports a deadlock when every process waits and none can continue.
# Each tool also gets a tiny program with a known mistake. It must report that
# mistake; otherwise its clean result for our program would prove nothing.
set -u
cd "$(dirname "$0")/.."
WORK=build/linux
OUT=results/phase2/linux_checks.txt
mkdir -p "$WORK" results/phase2
FAILED=0
say()    { echo "$*" | tee -a "$OUT"; }
result() { if [ "$1" = yes ]; then say "PASS  $2"; else say "FAIL  $2"; FAILED=1; fi; }
# show_log <log>: copy the end of a log into the result file
show_log() { if [ -s "$1" ]; then tail -n 15 "$1"; else echo "($1 is empty)"; fi | tee -a "$OUT"; }
# must_work <log> <command>: run a step we cannot do without; stop if it fails
must_work() {
    local log=$1; shift
    "$@" > "$log" 2>&1 && return
    result no "this step failed: $*"; show_log "$log"; exit 1
}

: > "$OUT"
say "Linux checks, $(date '+%d %B %Y'), $(. /etc/os-release; echo "$PRETTY_NAME"), $(nproc) CPU threads"
echo "== installing packages"
sudo -v
sudo apt-get update > "$WORK/apt.log" 2>&1      # may complain about extra sources; that is fine
must_work "$WORK/apt.log" sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y clang libomp-dev gcc libsimgrid-dev

# ---- 1. OpenMP: data races ----------------------------------------------------
say ""; say "== 1. OpenMP race check: ThreadSanitizer + Archer, $(clang --version | head -n 1)"
TSAN="clang -std=c11 -Ikit -g -O1 -fopenmp -fsanitize=thread"
must_work "$WORK/build.log" $TSAN -o "$WORK/omp_tsan" src/smog_omp.c   -lm
must_work "$WORK/build.log" $TSAN -o "$WORK/bad_race" tests/bad_race.c -lm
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
    [ $ok = no ] && show_log "$log"
done; done
unset OMP_TOOL_LIBRARIES ARCHER_OPTIONS TSAN_OPTIONS

# ---- 2. MPI: deadlocks ----------------------------------------------------------
say ""; say "== 2. MPI deadlock check: $(smpirun -version)"
must_work "$WORK/build.log" smpicc -std=gnu11 -Ikit -g -O1 -o "$WORK/mpi_sim"      src/smog_mpi.c
must_work "$WORK/build.log" smpicc -std=gnu11 -g -O1       -o "$WORK/bad_deadlock" tests/bad_deadlock.c
# the simulated computers: node-0 ... node-6, one process on each
cat > "$WORK/platform.xml" <<'XML'
<?xml version='1.0'?>
<!DOCTYPE platform SYSTEM "https://simgrid.org/simgrid.dtd">
<platform version="4.1">
  <zone id="world" routing="Full">
    <cluster id="lab" prefix="node-" suffix="" radical="0-6" speed="1Gf" bw="125MBps" lat="50us"/>
  </zone>
</platform>
XML
seq -f 'node-%g' 0 6 > "$WORK/hosts.txt"
# simulate <log> <processes> <program and arguments>
#   -analyze: check the MPI calls strictly and put a barrier into every collective
#   send-is-detached-thresh:0: every send waits for its receive, so no deadlock
#   can hide behind MPI's internal message buffers
simulate() {
    timeout 600 smpirun -np "$2" -platform "$WORK/platform.xml" -hostfile "$WORK/hosts.txt" \
        -analyze --cfg=smpi/send-is-detached-thresh:0 "${@:3}" > "$1" 2>&1
}
log=$WORK/bad_deadlock.log
simulate "$log" 2 "$WORK/bad_deadlock"
grep -q "Deadlock detected" "$log" && ok=yes || ok=no
result $ok "control: the program with a known deadlock is reported"
[ $ok = no ] && show_log "$log"
for p in 2 4 7; do for k in 0 1; do        # k = 1: the halo overlap of Phase 3
    log=$WORK/mpi_${p}_$k.log
    simulate "$log" $p "$WORK/mpi_sim" 120 1 "$WORK/mpi_$p.txt" --hours 2 \
        --hotspots "$WORK/h.txt" --probmap "$WORK/p.csv" --overlap $k
    code=$?
    # smog_mpi prints its TIMING line at the very end, so it must be there
    [ $code -eq 0 ] && grep -q "TIMING version=mpi workers=$p " "$log" \
        && ! grep -q "Deadlock detected" "$log" && ok=yes || ok=no
    result $ok "smog_mpi --overlap $k, tier S, 1 member, 2 hours, $p processes: must run to the end without a deadlock, exit code $code"
    [ $ok = no ] && show_log "$log"
done; done

say ""
[ $FAILED -eq 0 ] && say "ALL LINUX CHECKS PASSED" || say "SOME LINUX CHECKS FAILED"
echo "Result file: results/phase2/linux_checks.txt"
exit $FAILED
