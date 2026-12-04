#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONUTF8=1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
cd "$ROOT"
python -m unittest discover -s analysis -p 'test_*.py' -v
cd "$ROOT/eve-py/src"
python -m unittest test_mean_payoff_gr1 -v
cd "$ROOT/eve-py/ltl_lim_avg_checker"
python -m unittest \
  core.test_gr1_checker core.test_gr1_semantics core.test_gr1_witness_mp_fix \
  core.test_exact_feasibility.TestLtlAndGr1AgreeOnDisconnectedSupport -v
python -m unittest core.test_exact_feasibility core.test_exact_feasibility_unknown -v
# CAV 2027 review additions (items 9-11): new flags and their defaults.
python -m unittest core.test_review_feasibility_mode -v
cd "$ROOT/eve-py/src"
python -m unittest test_review_runner_profiling test_review_witness -v
