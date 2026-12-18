#!/usr/bin/env bash
set -euo pipefail

ASSET_BUCKET_ID="${HF_MULTIVLM_ASSET_BUCKET_ID:-mobilint/aries-multi-vlm-demo-assets}"
ASSET_BUCKET_URI="hf://buckets/${ASSET_BUCKET_ID}"
ULTRALYTICS_BUCKET_ID="${HF_ULTRALYTICS_ASSET_BUCKET_ID:-mobilint/aries-ultralytics-demo-assets}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${HF_DOWNLOAD_VENV_DIR:-$SCRIPT_DIR/.hf_venv}"
LOCAL_DIR="$SCRIPT_DIR/backend_vision/assets"

if [[ -d "${UV_USER_HOME:-}/.local/bin" ]]; then export PATH="${UV_USER_HOME}/.local/bin:$PATH"; fi
if [[ -d "$HOME/.local/bin" ]]; then export PATH="$HOME/.local/bin:$PATH"; fi
command -v uv >/dev/null 2>&1 || { echo "uv not found. Install uv first." >&2; exit 1; }

if [[ ! -d "$VENV_DIR" ]]; then uv venv "$VENV_DIR"; fi
VENV_PYTHON="$VENV_DIR/bin/python"
HF_CLI="$VENV_DIR/bin/hf"
uv pip install --python "$VENV_PYTHON" huggingface-hub
[[ -x "$HF_CLI" ]] || { echo "Cannot find hf CLI at $HF_CLI" >&2; exit 1; }

mkdir -p "$LOCAL_DIR"
echo "Downloading Multi-VLM assets from $ASSET_BUCKET_URI"
"$HF_CLI" buckets sync "$ASSET_BUCKET_URI" "$LOCAL_DIR" \
  --include "video/*.mp4"
mkdir -p "$LOCAL_DIR/mxq"
"$HF_CLI" buckets cp "hf://buckets/${ULTRALYTICS_BUCKET_ID}/mxq/yolo26s.mxq" \
  "$LOCAL_DIR/mxq/yolo26s-human.mxq"
echo "Vision assets downloaded to $LOCAL_DIR"
