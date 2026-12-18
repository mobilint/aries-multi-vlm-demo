#!/usr/bin/env bash
set -euo pipefail

MODEL="${VLLM_MODEL:-mobilint/Qwen3-VL-4B-Instruct-Batch16}"
DP_SIZE="${VLLM_DATA_PARALLEL_SIZE:-1}"
DP_LOCAL="${VLLM_DATA_PARALLEL_SIZE_LOCAL:-$DP_SIZE}"
MODEL_CONFIG="${VLLM_MODEL_LOADER_EXTRA_CONFIG:-}"
if [[ -z "$MODEL_CONFIG" ]]; then
  # One engine drives the three cards: it loads one text and one vision model per
  # card and schedules 3 x 16 sequences. encoder_images_per_step=3 admits one image
  # per card per scheduler step, so the first channels answer while the rest are
  # still being encoded. No max_batch_size: an explicit one is the total across cards.
  MODEL_CONFIG='{"dev_no":[1,2,3],"encoder_images_per_step":3}'
fi
DATA_PARALLEL=()
if [[ "$DP_SIZE" != 1 ]]; then
  # One engine per card instead: ~2 GB more host memory, ~10% more throughput.
  # Give each engine one image per step, e.g.
  # {"dev_no":[1,2,3],"encoder_input_tokens_per_step":1}.
  DATA_PARALLEL=(--data-parallel-size "$DP_SIZE" --data-parallel-size-local "$DP_LOCAL")
fi
# The vision encoder runs one image per NPU infer and its cost grows faster
# than the pixel count, so cap frames server-side: 640x360 keeps the bag and
# sitting presets as accurate as 1280x720 on the demo videos at a fifth of the
# time to first token; glasses and shirt colours lose a little. See README
# "VLM model and vLLM settings".
MAX_PIXELS="${VLLM_MAX_PIXELS:-230400}"
if ! [[ "$MAX_PIXELS" =~ ^[1-9][0-9]*$ ]]; then
  echo "VLLM_MAX_PIXELS must be a whole number of pixels, got: $MAX_PIXELS" >&2
  exit 1
fi

# Prefix caching is off so the demo fits a 16 GB host (with nothing else running); the
# cost is a slowdown too small to see. Set VLLM_ENABLE_PREFIX_CACHING=1 on a 32 GB host.
case "${VLLM_ENABLE_PREFIX_CACHING:-0}" in
  0) PREFIX_CACHING="--no-enable-prefix-caching" ;;
  1) PREFIX_CACHING="--enable-prefix-caching" ;;
  *)
    echo "VLLM_ENABLE_PREFIX_CACHING must be 0 or 1, got: $VLLM_ENABLE_PREFIX_CACHING" >&2
    exit 1
    ;;
esac

# Host memory, measured with 40-channel batches back to back:
# - With data parallel, vLLM starts one API server per engine by default (3 x ~1.5 GB);
#   the gateway is the only client, so one is enough.
# - The multimodal processor cache keeps every processed frame up to 4 GiB per API
#   server. Camera frames never repeat, so it never hits and only grew (+4.6 GB in 11 min).
# These demo settings are read above and passed as flags; vLLM warns about every VLLM_*
# variable it does not define, so keep them out of its environment.
unset VLLM_MODEL VLLM_DATA_PARALLEL_SIZE VLLM_DATA_PARALLEL_SIZE_LOCAL VLLM_MODEL_LOADER_EXTRA_CONFIG \
  VLLM_MAX_PIXELS VLLM_ENABLE_PREFIX_CACHING
echo "Starting vLLM model=$MODEL data_parallel=$DP_SIZE config=$MODEL_CONFIG $PREFIX_CACHING"
vllm serve "$MODEL" --host 127.0.0.1 --port 8000 --trust-remote-code \
  ${DATA_PARALLEL[@]+"${DATA_PARALLEL[@]}"} \
  --api-server-count 1 --mm-processor-cache-gb 0 \
  --model-loader-extra-config "$MODEL_CONFIG" \
  --mm-processor-kwargs "{\"max_pixels\": $MAX_PIXELS}" "$PREFIX_CACHING" &
VLLM_PID=$!
trap 'kill "$VLLM_PID" 2>/dev/null || true' EXIT INT TERM

for attempt in $(seq 1 180); do
  if curl -fsS http://127.0.0.1:8000/v1/models >/dev/null 2>&1; then
    echo "vLLM is ready; starting gateway"
    exec python /src/server.py --port 5000 --vllm-url http://127.0.0.1:8000 --model "$MODEL"
  fi
  if ! kill -0 "$VLLM_PID" 2>/dev/null; then wait "$VLLM_PID"; fi
  sleep 2
done
echo "Timed out waiting for vLLM" >&2
exit 1
