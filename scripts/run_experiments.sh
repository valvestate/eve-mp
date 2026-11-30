#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONUTF8=1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
OUT="$ROOT/outputs/experiments"
if [[ -e "$OUT" ]]; then
  echo "outputs/experiments already exists; no results will be overwritten." >&2
  exit 2
fi
mkdir -p "$OUT"
cd "$ROOT/eve-py/src"
run_batch() {
  python -m sweep.runner --manifest "sweep/manifests/$1.json" \
    --out-dir "$OUT/$1" --timeout 300 --measured-reps "$2" --warmup-reps 0
}
run_batch final_cycle_core_v1 5
run_batch final_cycle_boundary_v1 1
run_batch final_robot_corridor_v1 5
run_batch final_punishment_v1 3
run_batch final_charge_share_v1 3
run_batch final_temporal_v1 5
run_batch charge_share_enash_both_work_v1 3
