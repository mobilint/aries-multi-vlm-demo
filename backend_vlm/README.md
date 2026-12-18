# Multi VLM Demo gateway

The gateway accepts a question, takes the latest frame of every camera channel
from the vision service (`--vision-url`, `VISION_URL`; default
`http://127.0.0.1:18081`), fans the requests out to the local OpenAI-compatible
`vllm-mblt` server and relays each channel's streamed tokens over Socket.IO.
It owns the batch state and auto mode; browser tabs only show them.

```bash
uv run backend_vlm/src/server.py \
  --vllm-url http://127.0.0.1:8000 \
  --model mobilint/Qwen3-VL-4B-Instruct-Batch16 \
  --max-concurrency 48
```

Use `--max-concurrency 32` when the vLLM server is configured with two NPUs
and aggregate Batch16 capacity 32. The gateway deliberately keeps responses
as natural-language streams; structured match parsing is deferred until the
model behavior is measured on the target hardware.

Socket.IO events:

- `batch:ask`: `{source: "touch", generation_id, request_id, question, language}` (`language` is en, ko, ja or zh; missing
  means en). It turns auto mode off.
  The acknowledgement is `{accepted, reason?, message?, duplicate?}`. A resend with a known `generation_id`
  is answered from its outcome (running, finished, aborted) and never run twice.
- `batch:abort`: `{generation_id}`; an id whose `batch:ask` has not arrived yet is refused when it does. It turns
  auto mode off.
- `auto:set`: `{enabled}`; `auto:presets`: `{language, questions[]}` from the touch tab. With auto mode on, the
  gateway asks the presets in turn, 3 s after each batch that was not stopped
- `batch:snapshot`: the whole batch state, sent to a client on connect and when it asks for it
- `batch:start`, `channel:start`, `channel:token`, `channel:end`, `batch:throughput`, `batch:end`, `auto:state`: each
  carries a `seq` one higher than the previous event; a client that sees a gap asks for `batch:snapshot`.
  `channel:start` carries `image_url`, the frame that channel was asked about

HTTP endpoints:

- `GET /healthz`
- `GET /metrics`
- `GET /frames/<generation_id>/<channel>`: a channel's frame from one of the last two batches
