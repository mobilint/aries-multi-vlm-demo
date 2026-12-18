# VLM benchmark and answer review

Measures the demo's VLM path the way the gateway drives it: one camera frame
plus a preset question per request, streamed, `temperature 0`, 16 requests at
once (one NPU's Batch16 capacity). Every run records per-request time to first
token (TTFT), end-to-end time, token counts and the answer, so one run serves
both the latency table and a quality review.

Runs against any OpenAI-compatible server; on the demo host use `backend_vlm/.venv`.

```bash
cd backend_vlm/bench
../.venv/bin/python extract_frames.py --out frames --per-video 1   # 40 frames, 1280x720
../.venv/bin/python bench_vlm.py --frames frames \
    --question "Is anyone carrying a bag?" --question "Find Someone with glasses." \
    --concurrency 16 --rounds 3 --label 4b-mp640 --out results
```

- `--max-side N` downscales frames client-side; the demo caps them server-side
  with `--mm-processor-kwargs '{"max_pixels": N}'`, which is what `start.sh`
  passes (`VLLM_MAX_PIXELS`, default 230400 = 640x360).
- `--presets-json FILE` overrides the preset tasks from `src/prompting.py` for
  a prompt experiment. `presets_verdict_first.json` makes every preset start
  with `Yes.` or `No.` (rejected: 4B affirms eagerly); `presets_find_natural.json`
  is the find-style wording now used for the sitting and glasses presets.
- `--language ko|ja|zh` sends the questions with that answer language, as the
  touch screen does, and `--presets-json` then overrides that language's tasks;
  a key that is not a preset yet (a new Korean question, say) becomes one for the run.
  Its rows get a verdict only once `SEARCH_OBJECTS` in `src/prompting.py` names the
  object it searches for; until then `verdict` is null.
  Each row's `verdict` is the yes/no `answer_match` parses, Find presets included,
  although the card highlights only the bag preset and free questions.
- Results land in `results/<label>.jsonl`, one row per request, written after
  every round. An existing label is refused unless `--force` is given. The
  console line per round shows TTFT min/p50/p90/max, the slowest end-to-end
  time and the output token rate over the round.

Quality is judged by looking at the frames and the answers; there is no
automatic reference. Frames are plain JPEGs under `frames/`.
