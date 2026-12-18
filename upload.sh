#!/usr/bin/env bash
set -euo pipefail

ASSET_BUCKET_ID="${HF_MULTIVLM_ASSET_BUCKET_ID:-mobilint/aries-multi-vlm-demo-assets}"
ASSET_BUCKET_URI="hf://buckets/${ASSET_BUCKET_ID}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${HF_UPLOAD_VENV_DIR:-${HF_DOWNLOAD_VENV_DIR:-$SCRIPT_DIR/.hf_venv}}"
LOCAL_DIR="$SCRIPT_DIR/backend_vision/assets"

if [[ -d "$HOME/.local/bin" ]]; then export PATH="$HOME/.local/bin:$PATH"; fi
command -v uv >/dev/null 2>&1 || { echo "uv not found. Install uv first." >&2; exit 1; }
if [[ ! -d "$VENV_DIR" ]]; then uv venv "$VENV_DIR"; fi
VENV_PYTHON="$VENV_DIR/bin/python"
HF_CLI="$VENV_DIR/bin/hf"
uv pip install --python "$VENV_PYTHON" huggingface-hub
[[ -x "$HF_CLI" ]] || { echo "Cannot find hf CLI at $HF_CLI" >&2; exit 1; }
[[ -d "$LOCAL_DIR" ]] || { echo "Asset directory not found: $LOCAL_DIR" >&2; exit 1; }

echo "Uploading Multi-VLM assets to $ASSET_BUCKET_URI"
echo "This synchronizes the 40 CES27 mp4 files and deletes stale remote mp4 files."
"$HF_CLI" buckets sync "$LOCAL_DIR" "$ASSET_BUCKET_URI" \
  --delete \
  --include "video/*.mp4"
echo "Multi-VLM assets uploaded successfully."
