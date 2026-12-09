#!/bin/sh
# DwarvenDash sensor probe.
#
# One job: show which temperature inputs follow the CPU. A board's Super I/O chip (ite, nct) numbers its inputs
# temp1, temp2 ... and says nothing about what each is wired to, so this measures instead: it reads every temperature
# input, keeps every core busy for a while, reads them all again and prints what each did.
#
#   sh sensor-probe.sh [seconds]        (default 20; needs nothing but sh, awk and the kernel's /sys files)
#
# Reading it: an input that rises about as much as the CPU package does is the CPU (or sits right beside it). An input
# that barely moves is the board, the chipset or something that heats slowly. A reading of 127C or more is not a
# plausible temperature, often an input with nothing wired to it. Type is the chip's own setting for the input when
# it states one (the it87 driver: 4 thermistor, 3 thermal diode, 0 unused).
# HWMON_ROOT points it at another tree (the tests do).

ROOT=${HWMON_ROOT:-/sys/class/hwmon}
SECS=${1:-20}
WORK=$(mktemp -d) || exit 1
PIDS=""
cleanup() { for p in $PIDS; do kill "$p" 2>/dev/null; done; rm -rf "$WORK"; }
trap cleanup EXIT INT TERM

# chip, input, label, type, milli-degrees: one line per input, tab separated
snapshot() {
    for f in "$ROOT"/hwmon*/temp*_input; do
        [ -r "$f" ] || continue
        dir=${f%/*}; in=${f##*/}; in=${in%_input}
        printf '%s\t%s\t%s\t%s\t%s\n' "$(cat "$dir/name" 2>/dev/null)" "$in" \
            "$(cat "$dir/${in}_label" 2>/dev/null)" "$(cat "$dir/${in}_type" 2>/dev/null)" "$(cat "$f" 2>/dev/null)"
    done
}

snapshot > "$WORK/before"
[ -s "$WORK/before" ] || { echo "No temperature inputs under $ROOT"; exit 1; }

CORES=$(nproc 2>/dev/null || grep -c '^processor' /proc/cpuinfo)
echo "Reading ${SECS}s under load on ${CORES} core(s)..."
i=0
while [ "$i" -lt "$CORES" ]; do
    ( while :; do :; done ) &
    PIDS="$PIDS $!"
    i=$((i + 1))
done
sleep "$SECS"
snapshot > "$WORK/after"
for p in $PIDS; do kill "$p" 2>/dev/null; done
PIDS=""

awk -F'\t' '
    NR == FNR { key = $1 "\t" $2; label[key] = $3; type[key] = $4; was[key] = $5; order[++n] = key; next }
    { key = $1 "\t" $2; now[key] = $5 }
    END {
        for (i = 1; i <= n; i++) {
            k = order[i]; split(k, p, "\t")
            if (label[k] ~ /^(Package|Tctl|Tdie)/ && p[1] ~ /^(coretemp|k10temp|zenpower)/) cpu = now[k] - was[k]
        }
        printf "%-12s %-8s %-14s %-5s %8s %8s %8s  %s\n", "chip", "input", "label", "type", "before", "after", "change", "follows"
        for (i = 1; i <= n; i++) {
            k = order[i]; split(k, p, "\t"); d = now[k] - was[k]
            if (was[k] >= 127000) verdict = "not a plausible temperature (127C or more)"
            else if (cpu >= 3000 && d >= cpu / 2) verdict = "the CPU"
            else if (d <= 1000 && d >= -1000) verdict = "no, steady"
            else verdict = "a little"
            printf "%-12s %-8s %-14s %-5s %7.1fC %7.1fC %+7.1fC  %s\n", p[1], p[2], label[k], type[k], was[k] / 1000, now[k] / 1000, d / 1000, verdict
        }
        if (cpu < 3000) print "\nThe CPU package rose less than 3C, so nothing here can be matched to it. Try a longer time."
    }' "$WORK/before" "$WORK/after"
