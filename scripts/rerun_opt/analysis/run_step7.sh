#!/usr/bin/env bash
# Step 7: host check (old eve-mp-review:v3 baked 243a49a vs new eve-mp:v4 baked 59758ab),
# CYCLE-ANTI(5), ROBOT-CORRIDOR(16), CHARGE-SHARE(2,3) E-Nash (main-suite entries),
# interleaved, 3 rounds, order alternating per round; then the "after" preflight smoke.
# One container at a time, --network none, 300 s timeout, 1 measured rep, no warmup.
set -u
W=/home/banaspati/eve-mp-rerun-opt; O=$W/outputs/hostcheck; MAN=$W/work/hostcheck/hostcheck.json
OLD=eve-mp-review:v3; NEW=eve-mp:v4
own() { docker run --rm --network none --user 0 -v "$1":/s $NEW chown -R "$(id -u):$(id -g)" /s; }
step() { echo "[$(date -u +%FT%TZ)] $*"; }
mkdir -p $O && cp $MAN $O/ && sha256sum $MAN > $O/hostcheck.json.sha256
step "step7 start; old $(docker image inspect $OLD --format '{{.Id}}'), new $(docker image inspect $NEW --format '{{.Id}}')"
run() { # tag image round
  d=$O/r$3_$1; mkdir -p $d && chmod 777 $d
  docker run --rm --network none -v $MAN:/m.json:ro -v $d:/opt/eve-mp/outputs $2 bash -c \
    "cd eve-py/src && python -m sweep.runner --manifest /m.json --out-dir /opt/eve-mp/outputs/run --timeout 300 --measured-reps 1 --warmup-reps 0" > $d.log 2>&1
  step "round $3 $1 ($2) exit $?"; own $d
}
for r in 1 2 3; do
  if (( r % 2 )); then run old $OLD $r; run new $NEW $r; else run new $NEW $r; run old $OLD $r; fi
done
P=$W/outputs/preflight_after; mkdir -p $P && chmod 777 $P
docker run --rm --network none -v $P:/opt/eve-mp/outputs $NEW bash scripts/run_smoke.sh > $W/outputs/preflight_after.log 2>&1
step "preflight_after exit $?"; own $P
step "step7 end"
