# Mobilint Multi VLM Demo

This project is Mobilint's MLA400 Multi VLM Demo.
It extends the local ARIES Multi VLM Demo into a 40-channel Human Detection
pipeline plus a Batch16 Multi-VLM experience.

## Current implementation

- MLA400-oriented 40-channel vision layout
- Human Detection using the ARIES CV Demo YOLO26 asset
- Development video feeders reuse the existing ARIES demo videos
- `/monitoring` is the large-screen view
- `/touch` is the browser-based interactive input view
- The touch view uses an in-page keyboard; no Ubuntu/ GNOME OSK setup is required
- Auto mode (the switch at the top right of `/touch`) asks the six preset questions in turn, 3 s after
  each batch ends; the presets are editable in `frontend/public/questions/*.json`. It runs on the VLM
  gateway, which the touch tab gives its presets, so it keeps going when the touch tab reloads or drops
- While a batch runs, the send button turns into a stop button; stopping turns Auto mode off and
  clears the half-finished answers and the question on `/monitoring`
- The touch sidebar has a language selector (EN / 한국어 / 日本語 / 中文); it switches the UI text,
  the preset buttons and the VLM answer language. A monitoring tab in the same browser profile
  follows it (through a `storage` event); a monitor in another browser keeps its own language
- vLLM-MBLT Data Parallel streaming gateway using the four MLA400 NPUs
- Four live slots automatically use connected `/dev/video*` cameras; unavailable slots use demo videos
- Live power and temperature are read through the MBLT tracker path

## Development

Start the complete demo stack:

```bash
./run.sh
```

The frontend container serves a production build. For hot reload while working on
the UI, start the dev server in another shell instead:

```bash
cd frontend
npm install
npm run dev
```

Open `http://<host>:3000/monitoring` or `http://<host>:3000/touch` in any browser.

### Opening the demo from another machine

Browsers on other machines open the host by its LAN address
(`http://<host-ip>:3000/...`). Two things have to be in place for that:

- The host firewall (`ufw`) must allow 3000, 5000, and 18081/tcp. Docker
  publishes ports around `ufw`, so this only surfaces when the services run
  natively (`sudo ufw allow 3000/tcp` etc.).
- Next.js blocks dev resources (the HMR websocket, `/_next/*`) for
  non-localhost origins. `frontend/next.config.mjs` allows localhost and the
  `172.16.*.*` range in `allowedDevOrigins` (matched by host name, any port);
  add the address or name you open the dev server from if it is outside that
  range, or the page loads but the console fills with
  `WebSocket connection ... failed` and hot reload stops.

The `/touch` page turns Auto mode off as soon as the visitor taps the question field, picks a preset or
stops a batch.
The web keyboard provides visible pressed-key feedback and does not depend on
the host operating system's on-screen keyboard.

The gateway streams natural-language answers to the UI and derives a yes/no
verdict, which highlights the card, for the bag preset and for free-form
questions whose answer opens with yes or no (with or without a question mark).
The "Find ..." presets are searches, not yes/no questions, and highlight nothing;
a free-form find request (찾아줘, 探して, 找) is asked to answer with a count instead of
Yes/No, so it normally highlights nothing either (the model, not a word list, tells a
find request from a yes/no question). A free-form question that is not about the image ("2+1",
"explain Dijkstra's algorithm") is answered directly: free input gets its own system
instruction (`FREE_SYSTEM`), while the presets keep the one they were tuned with. The model, image size and
scheduler settings were chosen from measurements on MLA400; see
[VLM model and vLLM settings](#vlm-model-and-vllm-settings).

`ARIES Multi VLM Demo` is a three-container stack made up of the Vision
pipeline, VLM gateway/inference server, and frontend services:

- a native ARIES vision pipeline (`backend_vision`), one process
- one VLM inference/gateway container (`backend_vlm`)
- a Next.js dashboard (`frontend`)

The vision backend runs the 40-channel human detection layout and publishes an
MJPEG stream plus JSON detection snapshots. The frontend renders the Figma
large-screen monitoring view and touch-screen request view, with CSS overlays
for labels and result panels while the vision service supplies only video and
detection boxes.

## Architecture

```text
backend_vision (C++ / OpenCV / qbruntime)
  - Runs the ARIES demo binary
  - Loads local YAML layout/model/feeder configs
  - Runs the 40-channel human detection layout; four feeder indices are reserved for live cameras
  - Serves MJPEG stream and detection JSON on :8081, published on the host as :18081

frontend (Next.js / React / CSS)
  - Displays the live vision stream on :3000
  - Polls /detections and draws UI labels/badges over the video canvas
  - Provides responsive `/monitoring` and `/touch` routes
  - Includes an in-page touch keyboard with visible pressed-key feedback

backend_vlm (vLLM / Flask-SocketIO)
  - Starts vLLM with MLA400 data parallelism and the gateway on :5000
  - Uses the configured NPU device list and artifact batch defaults (text=16, vision=1)
  - Accepts ask/reset/prompt_config events over Socket.IO
  - Loads Qwen3-VL-4B-Instruct-Batch16 by default, frames capped to 640x360
  - Uses Mobilint NPU when available, otherwise CUDA GPU
```

## VLM model and vLLM settings

Measured on an MLA400 host (ARIES, mobilint-qb-runtime 1.6.0, vllm-mblt 0.10.1,
vLLM 0.32.0) with the 2026-12-05 Batch16 releases, driving the demo request
(system instruction + one 1280x720 camera frame + preset question, streamed,
`temperature 0`, 64 max tokens) at 16 requests per NPU. Tooling:
`backend_vlm/bench/`.

### Why the defaults are what they are

- **Qwen3-VL-4B-Instruct-Batch16** replaces 2B. On 40 demo frames and the four
  yes/no presets, judged by eye: 2B answers "a backpack on a shoulder, yes" on
  most frames without a bag (20/37 right); 4B is 36/37 and 8B 36/37, with 8B
  1.6x slower. Sitting is 39/40 for 4B. Glasses and black shirts are limited
  by the frame resolution rather than the model, and 640x360 costs a little
  there (table below). Three frames are excluded from the bag count as
  ambiguous, hence 37.
- **Frames are capped to 640x360 server-side** (`VLLM_MAX_PIXELS=230400`, passed
  as `--mm-processor-kwargs`). The vision encoder MXQ runs one image per NPU
  infer, serially, and its cost grows faster than the pixel count, so it is the
  whole time to first token (TTFT) at 16 concurrent requests. Prefill is not the
  bottleneck: a 256-token prefill chunk changes TTFT by about 3%.
- **One vLLM engine drives the three NPUs** (`{"dev_no":[1,2,3],...}`, no data
  parallel). It loads one text and one vision model per card, schedules 3 x 16
  sequences and encodes one image per card at a time. Against one engine per card
  (`--data-parallel-size 3`) it uses about 1.9 GB less host memory and finishes a
  40-channel batch about 13% later (table below); answers are identical.
  `VLLM_DATA_PARALLEL_SIZE=3` with `VLLM_MODEL_LOADER_EXTRA_CONFIG='{"dev_no":[1,2,3],"encoder_input_tokens_per_step":1}'`
  restores one engine per card on a host with memory to spare.
- **No `max_batch_size` in the loader config.** Without it vllm-mblt takes the
  release's batch per card (text 16, vision 1); an explicit one is the total
  across cards and also reaches the vision encoder, which fails allocation at 16.
- **`encoder_images_per_step: 3`** admits one image per card per scheduler step,
  so the first channels answer while the rest are still being encoded; without it
  most answers of a batch start together.
- **vllm-mblt and transformers-mblt come from wheels in `backend_vlm/wheels/`**,
  built from their `main` branches ahead of the next PyPI releases
  (`wheels/SOURCES.txt` records the commits). `backend_vlm/wheels/build.sh [ref] [ref]`
  rebuilds them. The image installs them without network access to GitHub.
- Preset wording. "Is anyone carrying a bag?" keeps "identify what you see,
  then answer Yes/No": forcing "Yes./No." as the first word made 4B answer
  yes eagerly (bag 30/37). The "Find ..." presets are search requests, so
  they answer with who matches, or with a fixed phrase ("No one is sitting",
  "No one with glasses is visible") when nobody does; the bench parses a
  match from that (`answer_match`), but the card does not highlight it. A "Found:/Not found:" or "Match:/No match." tag made 4B
  glue both tags together ("Found: Not found.") or describe a non-matching
  person after "Found:", so tags are not used. The black-shirt preset keeps
  "list the shirt colors, then say whether a black one is visible", which
  beat every find-style rewrite (31/36 vs 22-25/36). Accuracy counts the
  match `answer_match` parses, with "no match" as no.

### Latency, one NPU, 4B, 16 concurrent (TTFT = time to first token)

| Frame size | Prompt tokens | TTFT first / last | Bag | Sitting | Glasses | Black shirt |
|---|---|---|---|---|---|---|
| 1280x720 (original) | 992 | 2.8 s / 27.7 s | 35/37 | 40/40 | 30/35 | 30/36 |
| 1024x576 | 688 | - / 16.3 s | - | - | - | - |
| 768x432 | 448 | 0.8 s / 7.3 s | 35/37 | 39/40 | 27/35 | 32/36 |
| **640x360 (default)** | 332 | **0.6 s / 5.2 s** | **36/37** | 39/40 | 32/35 | 31/36 |
| 448x252 | 224 | 0.4 s / 3.2 s | misses small bags | - | - | - |

### Demo layout, three NPUs (`--data-parallel-size 3`), 4B at 640x360

Measured directly against vLLM; the gateway forwards up to
`VLM_MAX_CONCURRENCY` requests at once (48 = 3 NPUs x Batch16, the default in
`docker-compose.yml` and `server.py`).

| Load | TTFT first / p50 / last | Slowest answer complete |
|---|---|---|
| 48 channels at once | 0.6 s / 4.2-5.2 s / 6.4-7.5 s | 7-8 s (short answers), 11 s (scene descriptions) |
| 16 channels at once | 0.6 s / 2.0 s / 2.5 s | 3 s |

One engine against one engine per card, 40-channel batches back to back while the
vision server runs (host memory is the PSS of every demo process):

| Engine layout | Host memory | 40-channel batch | TTFT p50 / p90 |
|---|---|---|---|
| `--data-parallel-size 3` | 7.4 GB | 10.1 s | 5.1 / 6.9 s |
| **one engine, `dev_no` [1,2,3] (default)** | **5.5 GB** | 11.4 s | 5.9 / 7.9 s |

Raise `VLLM_MAX_PIXELS` (for example 331776 for 768x432) when small details
matter more than latency; TTFT grows roughly with the pixel count up to
768x432 (1.4x) and faster above it (5.3x at 1280x720 for 4x the pixels). The
encoder MXQ of these releases runs only
in `global8`, so vision core modes and encoder threads do not change the
numbers.

### Answer languages

The touch screen sends its language with every `batch:ask`; `src/prompting.py`
adds "Always answer in <language> only." to the English system instruction and
picks that language's preset task, and the bag and free-question verdicts are parsed
from the answer in that language. Korean asks for its bag preset as a search
("가방을 든 사람을 찾아줘."), so no Korean preset button highlights a card; only free
questions do. The preset buttons in `frontend/public/questions/<lang>.json`
must match `PRESET_QUESTIONS` (`backend_vlm/eval/test_language_presets.py` checks
it); a free-form question is answered in the selected language without a preset.
Japanese and Chinese translate the English buttons; Korean has its own set
(below).

Accuracy of the parsed match against hand labels of the 40 bench frames, 4B at
640x360 (ambiguous frames excluded, so the counts differ from the table above):

| Language | Black shirt | Glasses | Sitting | Bag |
|---|---|---|---|---|
| English | 28/34 | 27/29 | 39/40 | 36/36 |
| 한국어 (English set, not shown) | 27/34 | 24/29 | 36/40 | 32/36 |
| 日本語 | 29/34 | 25/29 | 37/40 | 34/36 |
| 中文 | 31/34 | 26/29 | 38/40 | 33/36 |

Every answer came back in the selected language and none hit the 64-token cap.
What the prompt experiments showed:

- Localized examples are copied verbatim: "어깨에 멘 백팩입니다. 예." for frames
  with no bag. Only the bag preset keeps examples, written in the answer
  language, because it still scored best that way.
- A binary fixed phrase pulls the answer to the first option: Chinese answered
  "能看到黑色衬衫" after listing only white shirts (18/34). The black-shirt
  preset therefore uses the find-style English task with a localized
  "nobody" phrase in every language (Chinese 30/34).
- Requiring a closing Yes/No word makes 4B affirm in every language (bag 11-26/36).
- Korean is the weakest language: it sometimes opens with "앉아 있는 사람은
  없습니다" and then describes a seated person, and its black-shirt answers are
  close to always "no". Published Korean results for Qwen3-VL-4B-Instruct are
  low as well: 19.9% on KMMMU (2B 14.2%, 8B 24.6%, Gemma-3-4B 20.5%), and
  45.7% on KorMedMCQA-V against 65.9% for the 4B Thinking variant, so
  multi-step instructions are a weak spot.

Korean therefore asks for one large, salient object or place per preset, in a
"find" form that names who matches or says that nobody does:

| Korean preset | Prompt | Accuracy | Matches in the 40 frames |
|---|---|---|---|
| 노트북을 사용하는 사람을 찾아줘. | Korean | 35/36 | 6 |
| 상자를 들고 있는 사람을 찾아줘. | Korean | 39/40 | 4 |
| 에스컬레이터나 계단에 있는 사람을 찾아줘. | Korean | 36/37 | 4 |
| 소파에 앉아 있는 사람을 찾아줘. | English task, Korean phrase | 39/39 | 8 |
| 가방을 든 사람을 찾아줘. | English task, Korean phrase | 35/36 | 11 |
| 각 카메라 화면의 장면을 설명해줘. | Korean | no verdict | - |

The prompt style was picked per preset from both variants: the English box task
mixed Japanese katakana into the answer ("카드보ックス"), the Korean bag task
missed 4 of 11 bags. Every answer was in Korean and at most 41 tokens.

Match rule for the "find" presets in Korean, Japanese and Chinese (bench only): answers
paraphrase the "nobody" phrase as often as they quote it ("사람이 가방을 들고 있지
않습니다", "座っている人は見当たりません", "没有坐着的人"), so the answer is split into
clauses and only the clauses that name the searched object (`SEARCH_OBJECTS`)
decide. One without a negation is a match and if all are negated it is a miss;
a negation about something else ("얼굴은 보이지 않습니다") does not undo a match,
and only when no clause names the object does any negation ("아무도 없습니다")
count as a miss. Re-scoring the stored answers with this rule changed two Chinese
matches, both to what the answer actually says (the table above uses it). Any
free input counts as a question, with or without ?, 吗 or か; its answer gets a
verdict when it opens with 예/네/아니요, はい/いいえ or 是/否.

An English preset is recognized in every language, but a localized button only in
its own language, so a Korean-only button sent with another language (a stale button right after a switch, a queued
question) is answered as a free question instead of failing the batch.
- The on-screen keyboard types Latin letters only; Korean, Japanese and Chinese
  visitors use the preset buttons or a hardware keyboard with an IME.

## Repository Layout

```text
.
|- frontend/             # Next.js UI
|- backend_vlm/          # Flask-SocketIO VLM server (one process per category)
|- backend_vision/       # Native C++ vision pipeline and configs
|- core_allocation.yaml  # NPU core assignment for vision + VLM (per category)
|- docker-compose.yml    # Main multi-service stack
|- docker-compose.gpu.yml
|- download.sh           # downloads large vision assets from Hugging Face buckets
|- run.sh                # starts the complete Docker Compose demo stack
|- stop.sh               # stops the complete Docker Compose demo stack
|- prepare_feeders.sh    # assigns connected /dev/video* devices to live slots
|- upload.sh             # syncs assets to the Multi-VLM Hugging Face bucket
|- update.sh             # Demo installer/setup/build script
```

## Demo Installer deployment

On an Ubuntu MLA400 target with this repository installed at
`~/aries-multi-vlm-demo`, run:

```bash
./update.sh
./run.sh
```

`update.sh` installs the Mobilint runtime, prepares the `uv` environment,
downloads the Batch16 model and Vision assets, prepares camera/video feeders,
and builds the three containers. `run.sh` starts the three-container stack from
those images without rebuilding, so it also works offline; after `git pull`, run
`update.sh` (or `docker compose build`) to pick up code changes.

Host memory: the demo fits a 16 GB host only with prefix caching off (the
default, `VLLM_ENABLE_PREFIX_CACHING=0`) and nothing but the demo running; the
margin is thin. Use a 32 GB host for exhibitions, where prefix caching can be
turned back on with `VLLM_ENABLE_PREFIX_CACHING=1` (`0` or `1` only). Put the
setting in a `.env` file next to `docker-compose.yml`: the desktop shortcut starts
`run.sh` from its own shell, so a variable exported in a terminal does not reach it.

Measured on an MLA400 host (PSS of the demo processes, 40-channel batches back to
back for 10 minutes; browsers not included):

| Process | Before | After |
|---|---|---|
| vLLM API server(s) | 4.6 GB at start, 9.2 GB after 11 min and growing | 1.2-1.3 GB |
| vLLM engines (3) | 3.9-5.8 GB | 4.3-4.9 GB |
| vLLM DP coordinator | 0.6 GB | 0.6 GB |
| Vision | 3.8 GB, 723 threads | 0.95 GB, ~80 threads |
| Gateway | up to 1.3 GB, growing | ~0.1 GB |
| Frontend server | 0.66 GB (`next dev`) | 0.08 GB (production build) |
| Total | 14.4 GB at start, 22.2 GB after 11 min | 7.3-8.0 GB, flat |

What changed, none of which alters frames, the UI or the VLM answers (all 400
benchmark answers were identical before and after):

- vLLM runs one API server (it defaulted to one per data-parallel engine) with
  `--mm-processor-cache-gb 0`: camera frames never repeat, so that cache never hit
  and only grew.
- The vision server preloads `libdecoder_threads.so`, which gives OpenCV's FFmpeg
  backend one decoder thread per video instead of one per CPU.
- The gateway uses Socket.IO's default ping (25 s / 20 s). A client that vanished
  without closing used to keep a queue of every batch for up to 90 minutes.
- The frontend image is a production build instead of `next dev`.
- `MALLOC_ARENA_MAX` and the mmap/trim thresholds make glibc return freed memory.
- 40-channel batches got slightly faster (12.2 s to 11.0 s per batch).

These were measured with one engine per card. One engine on the three cards (the
default since) drops the two extra engines and the DP coordinator: about 1.9 GB
less again, see "VLM model and vLLM settings".

## Ports and Endpoints

- `3000`: frontend UI
- `5000`: VLM Socket.IO gateway
- `18081`: vision HTTP server, published from :8081 inside the container.
  Port 8081 on the host is taken by the scheduler-adm worker wherever the
  machine is lent to the shared pool.

Vision backend endpoints:

- `GET /stream.mjpg`: MJPEG stream (8 channels: weapon left, fall/helmet right)
- `GET /detections`: JSON detection snapshot; each channel carries a `category` field
- `GET /layout`: current vision layout metadata
- `GET /healthz`: health check

There is no runtime mode-switching endpoint; both categories always stream in
parallel.

## NPU Core Allocation

`core_allocation.yaml` at the repo root is the single source of truth for how
the vision and VLM processes divide the ARIES NPU. It is mounted read-only into
every container at `/etc/aries/core_allocation.yaml`; the vision binary and the
two backend_vlm processes each read the entry for their own category (and, for
VLM, split their two submodules across the listed cores).

Schema:

```yaml
vision:
  <category>:                     # "weapon" | "fall" | "helmet"
    - {cluster: <int>, core: <int>}   # one or more cores; multi-threaded YOLO
    ...
vlm:
  <category>:                     # "weapon" | "fall"
    vision_target_cores: ["<cluster>:<core>", ...]  # single core, VLM vision encoder
    text_target_cores:   ["<cluster>:<core>", ...]  # single core, VLM text decoder
    vision_core_mode: "single"
    text_core_mode:   "single"
```

Rules that keep the four processes from stepping on each other:

- Each YOLO model uses its assigned core list; VLM submodules are
  single-request and get one core each.
- The VLM `vision` and `text` submodules pin to separate cores per category
  (transformers-mblt takes two kwargs, not one).
- Vision uses cluster 0: weapon on cores 0/1, fall on core 2, helmet on core 3.
  VLM uses cluster 1, with separate encoder/decoder cores for weapon and fall.
  All model allocations are disjoint.

Override the path with `ARIES_CORE_ALLOCATION_PATH` (both C++ and Python
loaders honor it). Local runs outside Docker fall back to a repo-relative
`core_allocation.yaml`.

## Current Runtime Behavior

### frontend

- Renders two VLM columns side by side (weapon left, fall / safety helmet right). There is no
  mode selector: both columns are always live and share the same 8-channel
  vision stream.
- Opens two Socket.IO connections, one per column: `ws://<host>:5000` (weapon)
  and `ws://<host>:5001` (fall).
- Reads the vision stream from `http://<host>:18081/stream.mjpg`
- Polls `http://<host>:18081/detections` and splits channels by their `category`
  field. Weapon channels go to the weapon VLM; fall and helmet channels share
  the fall VLM connection on port 5001 for both automatic and manual requests.
- Loads category-specific prompt bundles from
  `public/prompt-bundles/{weapon_detection,fall_detection}/<lang>` on start
  and pushes each one to its column's VLM process.
- Supports `en`, `ko`, `ja`, `zh` prompt bundles
- Lets the user change the detection threshold in the UI (applies to both columns)
- Auto-trigger eligibility is category-configurable in `frontend/app/settings.ts`
  and respects the UI detection threshold by default:
  - `weapon`: any label is eligible when its confidence is above the current UI threshold
  - `fall`: only label index `0` (`falling`) is eligible when its confidence is above the current UI threshold
  - `helmet`: only `helmet` is eligible above the right panel's threshold;
    `head` detections are excluded from overlays, detection snapshots, and VLM requests
  - The right panel's prompt bundle handles both categories and receives the
    original vision category so helmet detections are not interpreted as falls.

### backend_vlm

- Entrypoint: `backend_vlm/src/server.py`, one process per category
- Selected via `--category weapon|fall` and `--port <5000|5001>`
- Model pipeline: `backend_vlm/src/ImageTextToTextPipeline.py`
- Default model: `Qwen/Qwen2-VL-2B-Instruct`
- If Mobilint NPU is available, rewrites the model ID to `mobilint/...` and
  pins the vision encoder and text decoder to the disjoint core slots in
  `core_allocation.yaml` for its category.
- Only the `weapon` process initializes `mblt-tracker` (single NPU driver
  handle). The `fall` process emits an unavailable envelope on
  `system_metrics:get`, and the frontend surfaces system metrics from the
  weapon connection.
- If no NPU is available, requires CUDA; CPU-only execution is not supported by the current code path

### backend_vision

- Container command:

```bash
/workspace/build/src/demo/demo --http-port 8081
```

- Runs in headless mode when `--http-port` is used
- Loads these fixed config files at startup:
  - `backend_vision/assets/config/LayoutSetting_MLA100.yaml`
  - `backend_vision/assets/config/ModelSetting_MLA100.yaml`
  - `backend_vision/assets/config/FeederSetting_MLA100.yaml`
- Model YAML supports `pipeline_config` for detection post-processing and overlay rendering:
  - `labels`: label names used for overlay text and `/detections` metadata
  - `conf_threshold`, `iou_threshold`, `display_confidence_threshold`
  - `bbox_thickness`, `draw_label_text`, `draw_score_text`, `draw_detection_border`
  - `allowed_label_names`: filters both overlay rendering and `/detections`
  - legacy top-level `labels` remains supported
- YOLO26 model entries accept `input_dtype: uint8` (default, RGB bytes) or
  `input_dtype: float32` (RGB divided by 255 after letterboxing).
- The left column keeps four weapon channels. The right column uses the original
  fall demo videos in all four slots: `clip_0000.mp4` and `clip_0016.mp4` run
  fall detection above, while `clip_0042.mp4` and `clip_0023.mp4` run helmet
  detection in the bottom two slots.
  The model retains both output labels, `head` and `helmet`, but only `helmet`
  is displayed and forwarded to the VLM.
  Helmet detections appear in the stream and `/detections`, and are analyzed
  by the shared fall / safety helmet VLM panel.
- Current sample assets include:
  - `backend_vision/assets/mxq/yolo26s-weapon_uint8_input_260513.mxq`
  - `backend_vision/assets/layout/*.png`
  - `backend_vision/assets/video/positive/*.mp4`
  - `backend_vision/assets/video/negative/*.mp4`

## Running the Demo

### Prerequisites

- Docker Engine with Docker Compose plugin
- Existing Docker network named `mblt_int`
- For `backend_vision`:
  - Mobilint runtime/device access on the host
- For `backend_vlm`:
  - Mobilint NPU or CUDA-capable GPU
  - model cache access

Large vision assets are no longer stored with Git LFS. They are downloaded from Hugging Face buckets into `backend_vision/assets` before building or running the demo. The required asset layout is:

- `backend_vision/assets/config/*.yaml`
- `backend_vision/assets/layout/*`
- `backend_vision/assets/mxq/*`
- `backend_vision/assets/video/*.mp4`
- `backend_vision/assets/mxq/yolo26s-human.mxq`

Use the provided downloader for your platform:

```bash
./download.sh
```

```bat
```

The downloader uses `uv` to create a local `.hf_venv`, installs `huggingface-hub`,
and downloads the large assets from these default buckets:

- Multi-VLM videos: `mobilint/aries-multi-vlm-demo-assets` (`video/*.mp4`)
- Human detection model: `mobilint/aries-ultralytics-demo-assets`

The 40 videos are ordered as Lounge Area, Public Area, Office Area, and Booth
Area. `prepare_feeders.sh` regenerates the feeder map before startup: up to four
connected `/dev/video*` cameras occupy live channels 1-4, and remaining channels
fall back to the downloaded videos. `update.sh` calls this downloader during
installation, so no tutorial ZIP is required.

Rebuild the vision image after updating the detection backend:

```bash
docker compose up -d --build backend_vision
```

To override the source bucket or downloader virtualenv location, set:

- `HF_MULTIVLM_ASSET_BUCKET_ID`: Multi-VLM Hugging Face bucket ID
- `HF_ULTRALYTICS_ASSET_BUCKET_ID`: human model bucket ID
- `HF_DOWNLOAD_VENV_DIR`: virtualenv path for the downloader, default `.hf_venv`

The vision binary is built inside `backend_vision/vision.Dockerfile` and copied into the runtime image. This keeps the OpenCV libraries used at build time and runtime consistent across Ubuntu host versions.

### Standard startup

```bash
docker compose up --remove-orphans
```

or:

```bash
./run.sh
```

Then open `http://localhost:3000`.

### GPU override for VLM backend

To use the GPU-specific VLM image override:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --remove-orphans
```

The override only sets `HF_HUB_OFFLINE=0`, which is useful when the model cache
is not populated yet. The VLM container uses the four MLA devices directly.

## Build and Setup Script

`update.sh` is the environment bootstrap script for Ubuntu-like deployment targets. It does much more than updating source code.

It currently performs all of the following:

- cleans frontend build artifacts and temporary JPG files
- installs kernel headers, build tools, Mobilint packages, Docker, and other dependencies
- configures Git credential cache
- runs `git pull`
- runs `download.sh` to sync large vision assets from Hugging Face buckets
- builds the three Docker images; `backend_vlm` starts vLLM and its gateway in one container
- vLLM-MBLT downloads its model into the Docker-managed Hugging Face cache on first launch
- creates the external Docker network `mblt_int` if missing
- installs the `Multi VLM` (start, `run.sh`) and `Clear Multi VLM` (stop, `stop.sh`) desktop
  shortcuts into `~/.local/share/applications` with their icons in `~/.icons`, like the other
  ARIES demos; the browser is opened by hand (`http://<host>:3000/touch` and `/monitoring`)
- does not install host OS keyboard extensions

Because it installs packages, configures system services, and modifies Docker/user-group state, treat it as a provisioning script rather than a simple project update.

## Operational Notes

- `run.sh` starts the entire demo through Docker Compose, including vLLM-MBLT.
- `stop.sh` stops all services managed by this project's Compose stack.
- `docker-compose.yml` uses `privileged: true` for the Vision and vLLM services and mounts `/dev` into the containers.
- `docker compose up` starts exactly three services: `frontend`, `backend_vlm` (vLLM plus gateway), and `backend_vision`.
- The compose stack expects the external network `mblt_int`; it is not auto-created by `docker compose up`.
- The frontend auto-arms again only after no detection remains above the current threshold.

## Development Notes

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### VLM backend

The gateway and vLLM-MBLT server are Compose services. Run the complete demo
with `./run.sh`; vLLM owns NPUs 1, 2, and 3 and the gateway waits for its
health check before starting.

### Vision backend

```bash
cd backend_vision
mkdir -p build
cd build
cmake ..
make -j"$(nproc)"
./src/demo/demo --http-port 8081
```

The native demo reads `../assets/...` relative to the working directory, so run it from `backend_vision/build`.
