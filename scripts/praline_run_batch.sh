#!/usr/bin/env bash
# Run one Praline timing batch with provenance (Praline case study).
#   scripts/praline_run_batch.sh OUT_DIR [RUNNER ARGS...]
# OUT_DIR must not exist. Runs scripts/praline_tool_runner.py inside
# praline:1.3 (--network none, repo mounted read-only) on the .game files in
# eve-py/src/experiments/praline_v1/games and writes OUT_DIR/RUN-RECORD.md.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="$1"; shift
IMAGE=praline:1.3
INST=eve-py/src/sweep/manifests/praline_instances_v1.json
GAMES=eve-py/src/experiments/praline_v1/games
if [[ -e "$OUT_DIR" ]]; then echo "refusing: $OUT_DIR already exists" >&2; exit 2; fi
mkdir -p "$OUT_DIR"
OUT_ABS="$(cd "$OUT_DIR" && pwd)"
DIRTY=$(git -C "$ROOT" status --porcelain)
{
  echo "# Praline batch \`$(basename "$OUT_DIR")\` — run record"
  echo
  echo "- Date started (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Git SHA: $(git -C "$ROOT" rev-parse HEAD) (branch $(git -C "$ROOT" rev-parse --abbrev-ref HEAD))"
  if [[ -z "$DIRTY" ]]; then echo "- Tree status: clean"; else
    echo "- Tree status: DIRTY:"; echo '```'; echo "$DIRTY"; echo '```'; fi
  echo "- Docker image: $IMAGE, ID $(docker image inspect --format '{{.Id}}' $IMAGE)"
  echo "- Praline build versions:"; echo '```'
  docker run --rm --network none $IMAGE cat BUILD-VERSIONS.txt; echo '```'
  echo "- Instances: $INST, SHA-256 $(sha256sum "$ROOT/$INST" | cut -d' ' -f1)"
  echo "- Games: $GAMES/games.json, SHA-256 $(sha256sum "$ROOT/$GAMES/games.json" | cut -d' ' -f1)"
  echo "- Runner: python3 scripts/praline_tool_runner.py /home/opam/Praline/praline $GAMES $INST <out> $*"
  echo
  echo "## Host"
  echo "- CPU: $(lscpu | sed -n 's/^Model name: *//p') ($(nproc) logical CPUs)"
  echo "- RAM: $(free -h | awk '/^Mem:/{print $2}') total"
  echo "- OS: $(. /etc/os-release; echo "$PRETTY_NAME"), kernel $(uname -r)"
  echo "- Docker: $(docker version --format '{{.Server.Version}}') (server)"
  echo "- Load average at start: $(cut -d' ' -f1-3 /proc/loadavg)"
} > "$OUT_DIR/RUN-RECORD.md.part"
set +e
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$ROOT":/w:ro -v "$OUT_ABS":/o -w /w $IMAGE \
  python3 scripts/praline_tool_runner.py /home/opam/Praline/praline $GAMES $INST /o "$@" \
  > "$OUT_DIR/console.log" 2>&1
RC=$?
set -e
{
  cat "$OUT_DIR/RUN-RECORD.md.part"
  echo
  echo "## Completion"
  echo "- Date finished (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Runner exit code: $RC"
  echo "- Load average at end: $(cut -d' ' -f1-3 /proc/loadavg)"
} > "$OUT_DIR/RUN-RECORD.md"
rm "$OUT_DIR/RUN-RECORD.md.part"
echo "praline batch $(basename "$OUT_DIR") finished, exit $RC"
exit $RC
