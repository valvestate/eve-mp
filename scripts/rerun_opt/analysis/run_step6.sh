#!/usr/bin/env bash
# Step 6: rerun_opt_extension_v1, one series at a time, eve-mp:v4, 300 s, no warmup.
set -u
W=/home/banaspati/eve-mp-rerun-opt; C=$W/checkout; O=$W/outputs/rerun_opt_extension_v1
export EVE_MP_IMAGE=eve-mp:v4; IMG=eve-mp:v4
own() { docker run --rm --network none --user 0 -v "$1":/s $IMG chown -R "$(id -u):$(id -g)" /s; }
step() { echo "[$(date -u +%FT%TZ)] $*"; }
mkdir -p $O; cd $C
step "step6 start: $(git rev-parse HEAD), tree: [$(git status --porcelain | tr '\n' ' ')], image $(docker image inspect $IMG --format '{{.Id}}')"
for s in praline_power_2p robot_corridor praline_power_3p charge_share; do
  step "series $s start"
  scripts/review_docker.sh $O/.stage-$s bash -c "cd eve-py/src && python ../../scripts/rerun_opt/extension_driver.py $s /opt/eve-mp/outputs" > $O/$s.console.log 2>&1
  rc=$?; own $O/.stage-$s; mv $O/.stage-$s $O/stage-$s
  step "series $s exit $rc"
done
step "step6 end"
