#!/usr/bin/env bash
# Run one review batch with full provenance (CAV 2027 review items 9-12).
#   scripts/review_run_batch.sh OUT_DIR MANIFEST [RUNNER ARGS...]
# OUT_DIR (host) must not exist. MANIFEST is relative to eve-py/src.
# Writes OUT_DIR/RUN-RECORD.md (git commit + dirty status, image ID, host
# CPU/RAM/OS, manifest + SHA-256, date, exact command), then runs
#   python -m sweep.runner --manifest MANIFEST --out-dir outputs/<batch> RUNNER ARGS...
# inside eve-mp-review:v3 (networking disabled) via scripts/review_docker.sh,
# and finally records the end time and exit code.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="$1"; MANIFEST="$2"; shift 2
IMAGE="${EVE_MP_IMAGE:-eve-mp-review:v3}"
if [[ -e "$OUT_DIR" ]]; then
  echo "refusing: $OUT_DIR already exists" >&2; exit 2
fi
BATCH="$(basename "$OUT_DIR")"
STAGE="$(dirname "$OUT_DIR")/.stage-$BATCH"
mkdir -p "$(dirname "$OUT_DIR")"
SHA=$(git -C "$ROOT" rev-parse HEAD)
DIRTY=$(git -C "$ROOT" status --porcelain)
REC=$(mktemp)
{
  echo "# Review batch \`$BATCH\` — run record"
  echo
  echo "- Date started (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Git SHA: $SHA"
  echo "- Git branch: $(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
  if [[ -z "$DIRTY" ]]; then echo "- Tree status: clean"; else
    echo "- Tree status: DIRTY:"; echo '```'; echo "$DIRTY"; echo '```'; fi
  echo "- Checkout path: $ROOT"
  echo "- Docker image tag: $IMAGE"
  echo "- Docker image ID (full): $(docker image inspect --format '{{.Id}}' "$IMAGE")"
  echo "- Code delivery: working tree bind-mounted read-only and copied over the image's /opt/eve-mp"
  echo "  before the command (scripts/review_docker.sh); image not rebuilt; --network none."
  echo "- Manifest: eve-py/src/$MANIFEST"
  echo "- Manifest SHA-256: $(sha256sum "$ROOT/eve-py/src/$MANIFEST" | cut -d' ' -f1)"
  echo "- Runner command: python -m sweep.runner --manifest $MANIFEST --out-dir outputs/$BATCH $*"
  echo
  echo "## Host"
  echo "- Hostname: $(hostname)"
  echo "- CPU: $(lscpu | sed -n 's/^Model name: *//p') ($(nproc) logical CPUs)"
  echo "- RAM: $(free -h | awk '/^Mem:/{print $2}') total"
  echo "- OS: $(. /etc/os-release; echo "$PRETTY_NAME"), kernel $(uname -r)"
  echo "- Docker: $(docker version --format '{{.Server.Version}}') (server)"
  echo "- Load average at start: $(cut -d' ' -f1-3 /proc/loadavg)"
} > "$REC"
set +e
"$ROOT/scripts/review_docker.sh" "$STAGE" bash -c \
  "cd eve-py/src && python -m sweep.runner --manifest $MANIFEST --out-dir /opt/eve-mp/outputs/$BATCH $*" \
  > "$REC.console" 2>&1
RC=$?
set -e
# The stage directory is written by the image's user (uid 57439); hand it
# back to the host user before moving it into place.
docker run --rm --network none --user 0 -v "$(cd "$STAGE" && pwd)":/s "$IMAGE" \
  chown -R "$(id -u):$(id -g)" /s
mv "$STAGE/$BATCH" "$OUT_DIR"
rmdir "$STAGE"
cp "$ROOT/eve-py/src/$MANIFEST" "$OUT_DIR/manifest.json"
mv "$REC.console" "$OUT_DIR/console.log"
{
  cat "$REC"
  echo
  echo "## Completion"
  echo "- Date finished (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Runner exit code: $RC"
  echo "- Load average at end: $(cut -d' ' -f1-3 /proc/loadavg)"
  echo "- Note: session_*.json shows git_commit_full=null because the image has no git;"
  echo "  the SHA above is the out-of-band record (same convention as the paper's run)."
} > "$OUT_DIR/RUN-RECORD.md"
rm -f "$REC"
echo "batch $BATCH finished, exit $RC"
exit $RC
