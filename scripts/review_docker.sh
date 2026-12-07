#!/usr/bin/env bash
# Run a command inside the paper's image (eve-mp-review:v3) against THIS
# working tree, without rebuilding the image:
#   - the host tree is mounted read-only at /src;
#   - inside the container, /opt/eve-mp (the image's own baked-in copy of
#     commit 243a49a, owned by the image's default user) is replaced by a
#     copy of /src (minus .git and outputs/) before the command runs, so the
#     command sees the same paths, user, writable tree and pre-built
#     Matplotlib cache as the paper's runs;
#   - OUT_DIR (host) is mounted at /opt/eve-mp/outputs; it must not exist yet.
# Networking is disabled.
# Usage: scripts/review_docker.sh OUT_DIR CMD [ARGS...]
set -euo pipefail
IMAGE="${EVE_MP_IMAGE:-eve-mp-review:v3}"
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="$1"; shift
if [[ -e "$OUT_DIR" ]]; then
  echo "refusing: $OUT_DIR already exists (never overwrite an outputs directory)" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"
chmod 777 "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
exec docker run --rm --network none \
  -v "$ROOT":/src:ro \
  -v "$OUT_DIR":/opt/eve-mp/outputs \
  "$IMAGE" bash -c '
    set -e
    cd /opt/eve-mp
    find . -mindepth 1 -maxdepth 1 ! -name outputs -exec rm -rf {} +
    tar -C /src --exclude=./.git --exclude=./outputs -cf - . | tar -xf -
    exec "$@"' _ "$@"
