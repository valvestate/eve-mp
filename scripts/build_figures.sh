#!/usr/bin/env bash
# Render the paper's two figures (results.pdf, appendix.pdf) from the figure
# data in a copy of paper-assets, e.g. the one written by
# scripts/reproduce_paper.py (OUTPUT_DIR/paper-assets). Needs Matplotlib.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
ASSETS="${1:?usage: build_figures.sh PAPER_ASSETS_COPY (not paper-assets itself)}"
if [[ "$(cd "$ASSETS" && pwd)" == "$ROOT/paper-assets" ]]; then
  echo "refusing to overwrite the committed figures; pass a copy" >&2; exit 2
fi
cd "$ASSETS/figures"
python plot_results.py
python plot_appendix.py
