#!/usr/bin/env bash
# Rerun the EVE-MP experiments behind the paper, in the layout of records/.
#
#   scripts/run_paper_experiments.sh OUT_DIR [full|laptop] [BATCH...]
#
# Run it where EVE-MP runs (inside the Docker image, or in the eve-mp Conda
# environment). OUT_DIR must not exist unless BATCH names are given, in which
# case only those batches run (each must not exist yet). Every batch uses the
# runner settings of the paper's runs: timeout 300 s, no warmup, same
# repetitions and seeds. Afterwards compare with the paper's records:
#
#   python scripts/compare_with_records.py OUT_DIR
#
# Modes (times are the sums recorded on the paper's laptop, see README.md):
#   full    every batch below, about 6.5 h; Praline 3p level 8 needs ~8.5 GiB RAM.
#   laptop  everything except the three-player PRALINE extension
#           (extension/praline_power_3p, levels 6-8), about 3.8 h; fits 8 GiB RAM.
# The PRALINE 1.3 runs (records/praline/praline_tool) need a separate
# PRALINE image and are not run here; see README.md.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONUTF8=1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
OUT="${1:?usage: run_paper_experiments.sh OUT_DIR [full|laptop] [BATCH...]}"
MODE="${2:-full}"
shift $(( $# >= 2 ? 2 : 1 ))
case "$MODE" in full|laptop) ;; *) echo "mode must be full or laptop" >&2; exit 2 ;; esac
if [[ $# -eq 0 && -e "$OUT" ]]; then
  echo "$OUT already exists; no results will be overwritten." >&2; exit 2
fi
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

# name | manifest (relative to eve-py/src/sweep/manifests) | runner arguments
BATCHES=(
  "main/final_cycle_core_v1|final_cycle_core_v1|--measured-reps 5"
  "main/final_cycle_boundary_v1|final_cycle_boundary_v1|--measured-reps 1"
  "main/final_robot_corridor_v1|final_robot_corridor_v1|--measured-reps 5"
  "main/final_punishment_v1|final_punishment_v1|--measured-reps 3"
  "main/final_charge_share_v1|final_charge_share_v1|--measured-reps 3"
  "main/final_temporal_v1|final_temporal_v1|--measured-reps 5"
  "main/charge_share_enash_both_work_v1|charge_share_enash_both_work_v1|--measured-reps 3"
  "main/ext_16_16|final_temporal_ext_16_16_v1|--measured-reps 5"
  "review/review_gr1_validation_v1/runs|review_gr1_validation_v1|--measured-reps 3"
  "review/review_witness_v1/exports|review_witness_v1|--measured-reps 1"
  "review/review_witness_v1/timing|review_witness_timing_v1|--measured-reps 3 --seed 20261204"
  "review/review_charge_anash_v1/runs|review_charge_anash_v1|--measured-reps 3"
  "review/review_ablation_v1/runs|review_ablation_v1|--measured-reps 5 --seed 20261204"
  "praline/examples|praline_examples_v1|--measured-reps 5 --seed 20261204"
  "praline/scaling|praline_scaling_v1|--measured-reps 5 --seed 20261204"
  "praline/witness|praline_witness_v1|--measured-reps 1"
)
SERIES=(robot_corridor charge_share praline_power_2p)
[[ "$MODE" == full ]] && SERIES+=(praline_power_3p)

wanted() {  # wanted NAME: true if no BATCH filter was given or NAME is listed
  [[ ${#FILTER[@]} -eq 0 ]] && return 0
  local item; for item in "${FILTER[@]}"; do [[ "$item" == "$1" ]] && return 0; done; return 1
}
FILTER=("$@")

if ! (cd "$ROOT/eve-py/src/experiments/praline_v1" && sha256sum -c --quiet GENERATED.sha256 2>/dev/null); then
  echo "Generating the three-player PRALINE models (not in git) ..."
  bash "$ROOT/scripts/make_praline_models.sh"
fi

cd "$ROOT/eve-py/src"
for spec in "${BATCHES[@]}"; do
  IFS='|' read -r name manifest arguments <<< "$spec"
  wanted "$name" || continue
  [[ -e "$OUT/$name" ]] && { echo "refusing: $OUT/$name exists" >&2; exit 2; }
  echo "[$(date -u +%FT%TZ)] $name"
  # shellcheck disable=SC2086
  python -m sweep.runner --manifest "sweep/manifests/$manifest.json" --out-dir "$OUT/$name" \
    --timeout 300 --warmup-reps 0 $arguments
done
for series in "${SERIES[@]}"; do
  wanted "extension/$series" || continue
  [[ -e "$OUT/extension/$series" ]] && { echo "refusing: $OUT/extension/$series exists" >&2; exit 2; }
  echo "[$(date -u +%FT%TZ)] extension/$series"
  python ../../scripts/rerun_opt/extension_driver.py "$series" "$OUT/extension"
done
echo "[$(date -u +%FT%TZ)] done: $OUT"
