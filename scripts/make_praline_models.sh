#!/usr/bin/env bash
# Regenerate the 24 three-player PRALINE power-control models (7-81 MB each,
# not in git) offline, and check them against GENERATED.sha256.
# The builder reads PRALINE's four example games for their constants; the
# committed copies in eve-py/src/experiments/praline_v1/games/ serve as those
# examples. Existing identical files are kept; a different file is an error.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
GAMES="$ROOT/eve-py/src/experiments/praline_v1/games"
EXAMPLES="$(mktemp -d)"
trap 'rm -rf "$EXAMPLES"' EXIT
cp "$GAMES/praline_power_control_2p_L2.game" "$EXAMPLES/power_control_22.game"
cp "$GAMES/praline_medium_access_2p_E1.game" "$EXAMPLES/medium_access_21.game"
cp "$GAMES/praline_power_control_3p_L5.game" "$EXAMPLES/power_control.game"
cp "$GAMES/praline_medium_access_3p_E2.game" "$EXAMPLES/medium_access.game"
cd "$ROOT/eve-py/src"
python -m sweep.build_praline_manifests "$EXAMPLES"
python ../../scripts/rerun_opt/build_extension.py
cd experiments/praline_v1
sha256sum -c --quiet GENERATED.sha256
echo "All $(wc -l < GENERATED.sha256) generated models match GENERATED.sha256."
