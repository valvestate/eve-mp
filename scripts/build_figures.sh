#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
ASSETS="${1:-outputs/paper-assets}"
cd "$ASSETS"
python figures/plot_figures.py --data-dir figures --output-dir figures
