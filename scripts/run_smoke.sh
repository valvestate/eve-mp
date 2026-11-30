#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONUTF8=1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
OUT="$ROOT/outputs/smoke"
if [[ -e "$OUT" ]]; then
  echo "Choose a fresh extracted package: outputs/smoke already exists." >&2
  exit 2
fi
cd "$ROOT/eve-py/src"
python -m sweep.runner \
  --manifest sweep/manifests/final_package_smoke_v1.json \
  --out-dir "$OUT" --timeout 300 --measured-reps 1 --warmup-reps 0
python - "$OUT/results.jsonl" <<'PY'
import json, sys
rows = [json.loads(line) for line in open(sys.argv[1], encoding='utf-8')]
assert len(rows) == 3
assert all(r['process_status'] == 'success' and r['oracle_match'] is True for r in rows)
assert all(r['exit_code'] in (0, 1) and not r['stderr_tail'] for r in rows)
print('All three smoke verdicts match their expected answers.')
PY
