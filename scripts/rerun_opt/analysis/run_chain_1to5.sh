#!/usr/bin/env bash
# Rerun with the optimised solver, steps 1-5 of codex_prompt_rerun_optimised.md.
# Sequential, one container at a time, --network none, 300 s timeout, no warmup.
#   main suite: eve-mp:v4's own baked tree (= 59758ab exactly), scripts/run_experiments.sh,
#               as on Dec 2 (eve-mp-review:v3 + 243a49a);
#   everything else: eve-mp:v4 with the rerun-opt-records tree copied over /opt/eve-mp
#               (scripts/review_docker.sh; solver files identical to 59758ab).
set -u
W=/home/banaspati/eve-mp-rerun-opt
C=$W/checkout
O=$W/outputs
export EVE_MP_IMAGE=eve-mp:v4
IMG=eve-mp:v4
B=$C/scripts/review_run_batch.sh
D=$C/scripts/review_docker.sh
mkdir -p $O
cd $C
own() { docker run --rm --network none --user 0 -v "$1":/s $IMG chown -R "$(id -u):$(id -g)" /s; }
step() { echo "[$(date -u +%FT%TZ)] $*"; }
step "chain start: $(git rev-parse HEAD) ($(git rev-parse --abbrev-ref HEAD)), tree: [$(git status --porcelain | tr '\n' ' ')], image $(docker image inspect $IMG --format '{{.Id}}')"

# Step 1: tests (run_tests.sh + optimisation/Praline test modules not listed in it)
$D $O/tests bash -c "bash scripts/run_tests.sh > outputs/run_tests.log 2>&1; echo run_tests.sh exit \$? >> outputs/run_tests.log;
  cd eve-py/src && python -m unittest -v test_compute_gz_dead_state_regression test_envtransition_cache \
    mp_solver.test_exact_value_scc mp_solver.test_sepm_worklist test_praline_oracle > ../../outputs/extra_tests.log 2>&1;
  echo extra exit \$? >> ../../outputs/extra_tests.log"
own $O/tests; step "tests: $(tail -1 $O/tests/run_tests.log); $(tail -1 $O/tests/extra_tests.log)"

# Step 2: preflight smoke (before), image's own tree
mkdir -p $O/preflight_before && chmod 777 $O/preflight_before
docker run --rm --network none -v $O/preflight_before:/opt/eve-mp/outputs $IMG bash scripts/run_smoke.sh > $O/preflight_before.log 2>&1
step "preflight_before exit $?"; own $O/preflight_before

# Step 1 (cont.): differential checks on every main-suite punishment game
$D $O/differential bash -c "cd eve-py/src && python ../../scripts/rerun_opt/differential.py /opt/eve-mp/outputs/differential.jsonl \
  sweep/manifests/final_cycle_core_v1.json sweep/manifests/final_cycle_boundary_v1.json sweep/manifests/final_robot_corridor_v1.json \
  sweep/manifests/final_punishment_v1.json sweep/manifests/final_temporal_v1.json sweep/manifests/final_charge_share_v1.json \
  sweep/manifests/charge_share_enash_both_work_v1.json sweep/manifests/final_temporal_ext_16_16_v1.json" > $O/differential.log 2>&1
step "differential exit $?"; own $O/differential

# Step 3: main suite (308 runs) in the image's own tree, then the 16x16 extension (10 runs)
mkdir -p $O/main && chmod 777 $O/main
docker run --rm --network none --name eve-mp-experiments-v4 -v $O/main:/opt/eve-mp/outputs $IMG bash scripts/run_experiments.sh > $O/main.console.log 2>&1
step "main suite exit $?"; own $O/main
$B $O/main_ext/ext_16_16 sweep/manifests/final_temporal_ext_16_16_v1.json --timeout 300 --measured-reps 5 --warmup-reps 0
step "ext_16_16 done"

# Step 4: review experiments, arguments as in the Dec 4 review chain
R=$O/review
$B $R/review_gr1_validation_v1/runs sweep/manifests/review_gr1_validation_v1.json --timeout 300 --measured-reps 3 --warmup-reps 0
$B $R/review_witness_v1/exports sweep/manifests/review_witness_v1.json --timeout 300 --measured-reps 1 --warmup-reps 0
$B $R/review_witness_v1/timing sweep/manifests/review_witness_timing_v1.json --timeout 300 --measured-reps 3 --warmup-reps 0 --seed 20261204
$B $R/review_charge_anash_v1/runs sweep/manifests/review_charge_anash_v1.json --timeout 300 --measured-reps 3 --warmup-reps 0
$B $R/review_ablation_v1/runs sweep/manifests/review_ablation_v1.json --timeout 300 --measured-reps 5 --warmup-reps 0 --seed 20261204
$D $R/.stage-branch bash -c "cd eve-py/src && python ../../scripts/review_branch_check.py sweep/manifests/review_gr1_validation_v1.json /opt/eve-mp/outputs/branch_check" > $R/branch_check.log 2>&1
step "branch check exit $?"; own $R/.stage-branch; mv $R/.stage-branch/branch_check $R/review_gr1_validation_v1/branch_check; rmdir $R/.stage-branch

# Step 5: Praline case study (EVE-MP side as in the final Praline report, then Praline 1.3)
P=$O/praline
$B $P/examples sweep/manifests/praline_examples_v1.json --timeout 300 --measured-reps 5 --warmup-reps 0 --seed 20261204
$B $P/scaling sweep/manifests/praline_scaling_v1.json --timeout 300 --measured-reps 5 --warmup-reps 0 --seed 20261204
$B $P/witness sweep/manifests/praline_witness_v1.json --timeout 300 --measured-reps 1 --warmup-reps 0
$C/scripts/praline_run_batch.sh $P/praline_tool --reps 5 --timeout 300
step "praline tool done"

# Independent witness checks (untimed): review exports, CHARGE-SHARE A-Nash, Praline witnesses
chk() {  # chk BATCH_DIR OUT_JSONL
  docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp -v $C:/src:ro -v "$1":/b:ro -v "$(dirname "$2")":/o $IMG bash -c \
    "mkdir -p /tmp/t && cd /tmp/t && tar -C /src --exclude=./.git --exclude=./outputs -cf - . | tar -xf - && python scripts/review_check_witnesses.py /b /o/$(basename "$2")"
}
chk $R/review_witness_v1/exports $R/review_witness_v1/independent_checks.jsonl > $R/independent_checks.log 2>&1; step "witness checks (exports) exit $?"
chk $R/review_charge_anash_v1/runs $R/review_charge_anash_v1/independent_checks.jsonl >> $R/independent_checks.log 2>&1; step "witness checks (charge) exit $?"
chk $P/witness $P/independent_checks.jsonl > $P/independent_checks.log 2>&1; step "witness checks (praline) exit $?"
step "chain end"
