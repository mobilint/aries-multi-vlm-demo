#!/usr/bin/env bash
# Rebuild the vllm-mblt and transformers-mblt wheels the backend_vlm image installs.
#
# Usage: backend_vlm/wheels/build.sh [vllm-mblt ref] [transformers-mblt ref]   (default: main for both)
#
# The image installs these wheels instead of PyPI releases, so the demo can run unreleased fixes
# without network access at build time. SOURCES.txt records the commit each wheel was built from.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VLLM_REF="${1:-main}"
TRANSFORMERS_REF="${2:-main}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

build() {
  local name="$1" ref="$2"
  git clone --quiet "https://github.com/mobilint/$name.git" "$WORK/$name"
  git -C "$WORK/$name" checkout --quiet "$ref"
  uv build --wheel --quiet --out-dir "$WORK/dist" "$WORK/$name"
  echo "$name $(git -C "$WORK/$name" rev-parse HEAD) ($ref)" >> "$WORK/SOURCES.txt"
}

build vllm-mblt "$VLLM_REF"
build transformers-mblt "$TRANSFORMERS_REF"

rm -f "$HERE"/*.whl
cp "$WORK"/dist/*.whl "$HERE"/
cp "$WORK/SOURCES.txt" "$HERE/SOURCES.txt"
cat "$HERE/SOURCES.txt"
ls -1 "$HERE"/*.whl
