#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"
echo "Starting Multi VLM Demo..."
# Release exclusive V4L2 handles before probing connected cameras.
docker compose stop backend_vision
bash ./prepare_feeders.sh
# No --build: the images come from update.sh, and a rebuild needs network
# (apt, PyPI, GitHub), so it made the demo fail to start offline. Compose still
# builds an image that does not exist yet.
docker compose up --remove-orphans
