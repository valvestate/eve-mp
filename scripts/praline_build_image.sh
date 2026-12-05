#!/usr/bin/env bash
# Build the Praline 1.3 image (tag praline:1.3) from praline/Dockerfile.
#   scripts/praline_build_image.sh TARBALL LOG
# The build context is a temp dir holding only the Dockerfile and the
# tarball (sha256 checked again inside the Dockerfile).
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TAR="$1"; LOG="$2"
CTX=$(mktemp -d)
cp "$ROOT/praline/Dockerfile" "$TAR" "$CTX/"
mkdir -p "$(dirname "$LOG")"
{
  echo "# praline:1.3 build, $(date -u +%FT%TZ), git $(git -C "$ROOT" rev-parse HEAD)"
  echo "# tarball sha256: $(sha256sum "$TAR" | cut -d' ' -f1)"
  docker build --network host -t praline:1.3 "$CTX"
  echo "# image ID: $(docker image inspect --format '{{.Id}}' praline:1.3)"
  echo "# base image: $(docker image inspect --format '{{.Id}} {{.RepoDigests}}' ocaml/opam:debian-12-ocaml-4.14)"
  echo "# BUILD-VERSIONS.txt:"
  docker run --rm --network none praline:1.3 cat BUILD-VERSIONS.txt
} 2>&1 | tee "$LOG"
rm -rf "$CTX"
