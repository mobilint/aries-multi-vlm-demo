"""Multi VLM Demo gateway backed by vLLM's streaming API."""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from prompting import build_prompt, answer_verdict, normalize_language

from flask import Flask, Response, jsonify, request
from flask_socketio import SocketIO, emit

try:
    from mblt_tracker import NPUDeviceTracker
except Exception:  # pragma: no cover
    NPUDeviceTracker = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Multi VLM Demo gateway")
    parser.add_argument("--host", default=os.getenv("VLM_GATEWAY_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("VLM_GATEWAY_PORT", "5000")))
    parser.add_argument("--vllm-url", default=os.getenv("VLLM_BASE_URL", "http://127.0.0.1:8000"))
    # The gateway takes each batch's frames from the vision service itself.
    parser.add_argument("--vision-url", default=os.getenv("VISION_URL", "http://127.0.0.1:18081"))
    parser.add_argument("--model", default=os.getenv("VLLM_MODEL", "mobilint/Qwen3-VL-4B-Instruct-Batch16"))
    # Three data-parallel engines of a Batch16 MXQ take 48 requests at once; keep in step with docker-compose.yml.
    parser.add_argument("--max-concurrency", type=int, default=int(os.getenv("VLM_MAX_CONCURRENCY", "48")))
    return parser.parse_args()


args = parse_args()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
app = Flask(__name__)
socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    # Every event goes to every client, and a client that vanished without closing (a reloaded
    # tab, a dropped long-poll) keeps a queue until its ping times out. At 1800 s + 3600 s that
    # held about 20 MB per batch for up to 90 minutes; the library defaults drop it within ~45 s.
    ping_timeout=20,
    ping_interval=25,
)
executor = ThreadPoolExecutor(max_workers=max(1, args.max_concurrency), thread_name_prefix="vlm-channel")
frame_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="vision-frame")
generation_lock = threading.Lock()
generation_events: dict[str, threading.Event] = {}
generation_futures: dict[str, list[Any]] = {}
generation_stats: dict[str, dict[str, float]] = {}
npu_tracker = None
METRICS_MIN_INTERVAL_S = 1.0
metrics_lock = threading.Lock()
metrics_cache: dict[str, Any] = {"at": 0.0, "value": None}

# The gateway is the only owner of batch state; tabs render it instead of guessing it from events.
# Every batch event carries the next seq and is emitted while state_lock is held, so all clients get
# events in seq order and a snapshot (sent on connect, or on request after a gap) is consistent with
# the events that follow it. Lock order: state_lock, then generation_lock.
state_lock = threading.Lock()
batch_state: dict[str, Any] = {"seq": 0, "generation_id": "", "question": "", "status": "idle",
                               "total": 0, "tps": 0.0, "channels": {}, "auto": {"enabled": True}}
# Outcome of recent generation ids ("running", "finished", "aborted"). A tab resends batch:ask with
# the same id when it got no acknowledgement; a known id is answered from here instead of run again.
recent_generations: OrderedDict[str, str] = OrderedDict()
RECENT_GENERATIONS_MAX = 64
# The frames each recent batch was asked about, served at /frames/<generation_id>/<channel>.
batch_frames: OrderedDict[str, dict[int, bytes]] = OrderedDict()
BATCH_FRAMES_MAX = 2

# Auto mode lives here, so it keeps running when a touch tab stalls, reloads or disconnects. A touch
# tab turns it on or off and sends its preset questions; the gateway asks them in turn, this long
# after the previous batch ends.
AUTO_INTERVAL_S = 3.0
auto_presets: dict[str, Any] = {"language": "en", "questions": [], "index": 0}
auto_timer: threading.Timer | None = None


def remember_generation(generation_id: str, outcome: str) -> None:
    recent_generations[generation_id] = outcome
    recent_generations.move_to_end(generation_id)
    while len(recent_generations) > RECENT_GENERATIONS_MAX:
        recent_generations.popitem(last=False)


def publish(event: str, payload: dict[str, Any], apply=None) -> None:
    """Apply an event to batch_state and broadcast it with its seq, in one step.

    An event of a batch that is no longer the current one (a channel still finishing after its
    batch ended) is dropped, so it never lands on the next batch's cards.
    """
    with state_lock:
        generation_id = payload.get("generation_id")
        if generation_id is not None and generation_id != batch_state["generation_id"]:
            return
        if apply is not None:
            apply(batch_state)
        batch_state["seq"] += 1
        socketio.emit(event, {**payload, "seq": batch_state["seq"]})


def batch_snapshot() -> dict[str, Any]:
    return {**batch_state, "auto": dict(batch_state["auto"]),
            "channels": {key: dict(value) for key, value in batch_state["channels"].items()}}


@app.after_request
def add_cors_headers(response):
    # The monitoring UI runs on port 3000 while metrics are served on 5000.
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


def vllm_endpoint() -> str:
    return args.vllm_url.rstrip("/") + "/v1/chat/completions"


def vllm_ready() -> bool:
    try:
        with urllib.request.urlopen(args.vllm_url.rstrip("/") + "/health", timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def vision_get(path: str, timeout: float = 3.0) -> bytes:
    with urllib.request.urlopen(args.vision_url.rstrip("/") + path, timeout=timeout) as response:
        return response.read()


def vision_channels() -> list[int]:
    """Every camera channel the vision service publishes; all of them are asked."""
    payload = json.loads(vision_get("/detections"))
    return sorted(int(channel["channel_index"]) for channel in payload.get("channels") or [])


def vision_frame(channel_index: int) -> bytes:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            frame = vision_get(f"/frame?channel={channel_index}")
            if frame:
                return frame
        except Exception as exc:  # the feeder may not have a frame yet
            last_error = exc
        time.sleep(0.2 * (attempt + 1))
    raise RuntimeError(f"source frame {channel_index} unavailable: {last_error}")


def request_body(question: str, image_data_url: str, language: str) -> bytes:
    instruction, user_question = build_prompt(question, language)
    return json.dumps({
        "model": args.model,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": image_data_url}},
                {"type": "text", "text": user_question},
            ]},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0,
        "repetition_penalty": 1.1,
        "max_tokens": 64,
    }).encode("utf-8")


def sse_event(line: bytes) -> tuple[str | None, dict[str, Any] | None]:
    if not line.startswith(b"data:"):
        return None, None
    raw = line[5:].strip()
    if not raw or raw == b"[DONE]":
        return None, None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, None
    choices = data.get("choices") or []
    delta = choices[0].get("delta") if choices else None
    content = delta.get("content") if isinstance(delta, dict) else None
    return content if isinstance(content, str) else None, data.get("usage")


def throughput_payload(generation_id: str, request_id: str, stats: dict[str, float]) -> dict[str, Any]:
    total_tokens = stats["prompt_tokens"] + stats["completion_tokens"]
    elapsed_s = max(0.001, time.monotonic() - stats["started_at"])
    return {
        "generation_id": generation_id,
        "request_id": request_id,
        "prompt_tokens": int(stats["prompt_tokens"]),
        "completion_tokens": int(stats["completion_tokens"]),
        "total_tokens": int(total_tokens),
        "elapsed_s": elapsed_s,
        "tps": total_tokens / elapsed_s,
    }


def emit_throughput(generation_id: str, request_id: str) -> None:
    with generation_lock:
        stats = generation_stats.get(generation_id)
        if not stats:
            return
        payload = throughput_payload(generation_id, request_id, stats)
    publish("batch:throughput", payload, lambda state: state.update(tps=payload["tps"]))


def run_channel(generation_id: str, request_id: str, channel_index: int, frame: bytes | None, question: str,
                language: str, stop: threading.Event) -> None:
    key = str(channel_index)

    def update_channel(**fields):
        return lambda state: state["channels"].setdefault(key, {}).update(fields)

    base = {"generation_id": generation_id, "request_id": request_id, "channel_index": channel_index}
    image_url = f"/frames/{generation_id}/{channel_index}" if frame else ""
    publish("channel:start", {**base, "image_url": image_url},
            update_channel(status="active", text="", image_url=image_url, verdict=None, error=None))
    aborted = stop.is_set()
    error = None if frame else "The camera frame is not available."
    usage: dict[str, Any] = {}
    answer = ""
    try:
        if not aborted and not error:
            image_data_url = "data:image/jpeg;base64," + base64.b64encode(frame).decode("ascii")
            vllm_request = urllib.request.Request(
                vllm_endpoint(), data=request_body(question, image_data_url, language),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(vllm_request, timeout=300) as response:
                for line in response:
                    if stop.is_set():
                        aborted = True
                        break
                    token, event_usage = sse_event(line)
                    if isinstance(event_usage, dict):
                        usage = event_usage
                    if token:
                        answer += token
                        publish("channel:token", {**base, "token": token}, update_channel(text=answer))
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            detail = ""
        error = f"{exc} {detail}".strip()
        logging.warning("VLM channel %s failed: %s", channel_index, error)
    except (urllib.error.URLError, TimeoutError) as exc:
        error = str(exc)
        logging.warning("VLM channel %s failed: %s", channel_index, exc)
    except Exception as exc:  # one channel must not kill the batch
        error = str(exc)
        logging.exception("VLM channel %s failed", channel_index)
    finally:
        with generation_lock:
            stats = generation_stats.get(generation_id)
            if stats and usage:
                stats["prompt_tokens"] += float(usage.get("prompt_tokens") or 0)
                stats["completion_tokens"] += float(usage.get("completion_tokens") or 0)
        aborted = aborted or stop.is_set()
        verdict = None
        if not error and not aborted:
            try:
                verdict = answer_verdict(question, answer, language)
            except Exception:
                logging.exception("VLM channel %s verdict failed", channel_index)
        publish("channel:end", {**base, "aborted": aborted, "error": error, "verdict": verdict,
                                "prompt_tokens": usage.get("prompt_tokens"),
                                "completion_tokens": usage.get("completion_tokens")},
                update_channel(status="error" if error else "aborted" if aborted else "done",
                               verdict=verdict, error=error))
        emit_throughput(generation_id, request_id)


def fetch_frames(channel_indexes: list[int]) -> dict[int, bytes]:
    def fetch(channel_index: int) -> tuple[int, bytes | None]:
        try:
            return channel_index, vision_frame(channel_index)
        except Exception as exc:
            logging.warning("%s", exc)
            return channel_index, None
    return {index: frame for index, frame in frame_executor.map(fetch, channel_indexes) if frame}


def run_batch(generation_id: str, request_id: str, question: str, language: str, channel_indexes: list[int],
              stop: threading.Event) -> None:
    try:
        frames = fetch_frames(channel_indexes) if not stop.is_set() else {}
        with state_lock:
            batch_frames[generation_id] = frames
            while len(batch_frames) > BATCH_FRAMES_MAX:
                batch_frames.popitem(last=False)
        for channel_index in channel_indexes:
            if stop.is_set():
                break
            future = executor.submit(run_channel, generation_id, request_id, channel_index,
                                     frames.get(channel_index), question, language, stop)
            with generation_lock:
                generation_futures[generation_id].append(future)
        # Wait for every channel, even when one raised: the batch must not end while others still stream.
        for future in list(generation_futures.get(generation_id, [])):
            try:
                future.result()
            except Exception:
                logging.exception("VLM channel task failed")
    finally:
        with generation_lock:
            generation_futures.pop(generation_id, None)
            stats = generation_stats.pop(generation_id, None)
            generation_events.pop(generation_id, None)
        if stats:
            payload = throughput_payload(generation_id, request_id, stats)
            publish("batch:throughput", payload, lambda state: state.update(tps=payload["tps"]))
        aborted = stop.is_set()

        def end_batch(state: dict[str, Any]) -> None:
            # Channels never submitted (stopped early) end with the batch.
            for channel in state["channels"].values():
                if channel.get("status") in ("queued", "active"):
                    channel["status"] = "aborted"
            state["status"] = "aborted" if aborted else "finished"
            remember_generation(generation_id, state["status"])

        # The status leaves "running" here, so a client that asks again on batch:end is accepted.
        publish("batch:end", {"generation_id": generation_id, "request_id": request_id, "aborted": aborted},
                end_batch)
        # A stop turns auto mode off, but it may have been switched on again while this batch drained.
        schedule_auto()


def start_batch(generation_id: str, request_id: str, question: str, language: str,
                manual: bool) -> dict[str, Any]:
    """Start a batch on every vision channel, or say why not. The return value is the acknowledgement."""
    def refusal() -> dict[str, Any] | None:
        outcome = recent_generations.get(generation_id)
        if outcome is not None:
            # A resend of a request this gateway already has: report it, never run it twice.
            return {"accepted": outcome != "aborted", "duplicate": True, "reason": outcome,
                    "generation_id": generation_id}
        if batch_state["status"] == "running":
            return {"accepted": False, "reason": "busy", "message": "Another VLM request is already running. Please wait."}
        return None

    with state_lock:
        refused = refusal()
    if refused:
        return refused
    try:
        channel_indexes = vision_channels()
    except Exception as exc:
        logging.warning("Vision channels unavailable: %s", exc)
        channel_indexes = []
    if not channel_indexes:
        return {"accepted": False, "reason": "vision", "message": "Waiting for camera channels…"}
    with state_lock:
        # Checked again: the lock was released while the channel list was fetched.
        refused = refusal()
        if refused:
            return refused
        if not manual and not batch_state["auto"]["enabled"]:
            # Auto mode was turned off while this preset was being prepared.
            return {"accepted": False, "reason": "auto-off"}
        remember_generation(generation_id, "running")
        # Registered before the batch thread starts, so a batch:abort sent right after batch:ask finds it.
        stop = threading.Event()
        with generation_lock:
            generation_events[generation_id] = stop
            generation_futures[generation_id] = []
            generation_stats[generation_id] = {
                "started_at": time.monotonic(),
                "prompt_tokens": 0.0,
                "completion_tokens": 0.0,
            }
        if manual:
            # A visitor's own question ends auto mode, as typing does on the touch screen.
            cancel_auto_timer()
            batch_state["auto"] = {"enabled": False}
        batch_state.update(generation_id=generation_id, question=question, status="running",
                           total=len(channel_indexes), tps=0.0,
                           channels={str(index): {"status": "queued", "text": ""} for index in channel_indexes})
        batch_state["seq"] += 1
        # Sent before the acknowledgement, so the asking tab sees the batch running before it stops waiting.
        socketio.emit("batch:start", {"generation_id": generation_id, "request_id": request_id,
                                      "question": question, "total": len(channel_indexes),
                                      "channel_indexes": channel_indexes, "auto": dict(batch_state["auto"]),
                                      "concurrency": args.max_concurrency, "seq": batch_state["seq"]})
    socketio.start_background_task(run_batch, generation_id, request_id, question, language, channel_indexes, stop)
    return {"accepted": True, "generation_id": generation_id}


def cancel_auto_timer() -> None:
    global auto_timer
    if auto_timer is not None:
        auto_timer.cancel()
        auto_timer = None


def schedule_auto(delay: float = AUTO_INTERVAL_S) -> None:
    """Ask the next preset after delay, if auto mode is on and nothing is running."""
    global auto_timer
    with state_lock:
        cancel_auto_timer()
        if not batch_state["auto"]["enabled"] or not auto_presets["questions"] or batch_state["status"] == "running":
            return
        auto_timer = threading.Timer(delay, run_auto)
        auto_timer.daemon = True
        auto_timer.start()


def run_auto() -> None:
    global auto_timer
    with state_lock:
        auto_timer = None
        if not batch_state["auto"]["enabled"] or batch_state["status"] == "running":
            return
        questions = auto_presets["questions"]
        if not questions:
            return
        question = questions[auto_presets["index"] % len(questions)]
        language = auto_presets["language"]
    if not vllm_ready():
        schedule_auto()
        return
    generation_id = str(uuid.uuid4())
    result = start_batch(generation_id, generation_id, question, language, manual=False)
    if result.get("accepted"):
        with state_lock:
            auto_presets["index"] += 1
    elif result.get("reason") != "busy":
        # Vision not ready yet: try again; a busy gateway reschedules when its batch ends.
        schedule_auto()


def set_auto(enabled: bool) -> None:
    def apply(state: dict[str, Any]) -> None:
        state["auto"] = {"enabled": enabled}
    publish("auto:state", {"enabled": enabled}, apply)
    if enabled:
        schedule_auto()
    else:
        with state_lock:
            cancel_auto_timer()


def npu_metrics() -> dict[str, Any]:
    global npu_tracker
    if npu_tracker is None and NPUDeviceTracker is not None:
        try:
            npu_tracker = NPUDeviceTracker(interval=1.0)
            if hasattr(npu_tracker, "start"):
                npu_tracker.start()
        except Exception as exc:
            logging.warning("NPU tracker unavailable: %s", exc)
            npu_tracker = False
    if not npu_tracker:
        return {"available": False, "power_w": None, "temperature_c": None,
                "utilization_pct": None, "source": "mblt_tracker"}
    # The tracker keeps every 1 s sample since start() and get_metric() summarizes all of them,
    # holding the GIL: after 19 h one call took ~0.5 s, two polling tabs saturated the process,
    # and the websocket reader could no longer take in a batch:ask before the ping timeout.
    # Summarize at most once a second and reset after each read, so a reading covers only the
    # samples since the previous one (it used to be the average since the gateway started).
    with metrics_lock:
        now = time.monotonic()
        if metrics_cache["value"] is not None and now - metrics_cache["at"] < METRICS_MIN_INTERVAL_S:
            return metrics_cache["value"]
        try:
            values = npu_tracker.get_metric() or {}
            npu_tracker.reset()
        except Exception as exc:
            return {"available": False, "error": str(exc), "power_w": None,
                    "temperature_c": None, "utilization_pct": None, "source": "mblt_tracker"}
        power = values.get("avg_npu_rail_power_w") or values.get("avg_power_w")
        if power is None and metrics_cache["value"] is not None:
            # No new sample since the last reset: keep showing the previous reading.
            return metrics_cache["value"]
        result = {"available": True,
                  "power_w": power,
                  "temperature_c": values.get("avg_temperature_c"),
                  "utilization_pct": values.get("avg_utilization_pct"),
                  "source": "mblt_tracker/mbltml"}
        metrics_cache.update(at=now, value=result)
        return result


@app.get("/healthz")
def healthz():
    if not vllm_ready():
        return jsonify({"ok": False}), 503
    return jsonify({"ok": True, "model": args.model, "max_concurrency": args.max_concurrency,
                    "vllm_url": args.vllm_url})


@app.get("/metrics")
def metrics():
    response = jsonify({"timestamp": time.time(), "npu": npu_metrics(),
                        "model": args.model, "max_concurrency": args.max_concurrency})
    response.headers["Access-Control-Allow-Origin"] = "*"
    return response


@app.get("/frames/<generation_id>/<int:channel_index>")
def frame(generation_id: str, channel_index: int):
    """The frame a channel of a recent batch was asked about."""
    with state_lock:
        image = batch_frames.get(generation_id, {}).get(channel_index)
    if image is None:
        return Response("frame not found\n", status=404, mimetype="text/plain")
    # Not kept by the browser: a frame is shown once per batch, and cached images piled up in Firefox.
    return Response(image, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


@socketio.on("connect")
def handle_connect(auth: Any = None):
    # Events sent while a tab was away are not replayed; the snapshot replaces them.
    with state_lock:
        emit("batch:snapshot", batch_snapshot())


@socketio.on("batch:snapshot")
def handle_batch_snapshot(payload: Any = None):
    """A tab that saw a gap in seq asks for the whole state again."""
    with state_lock:
        emit("batch:snapshot", batch_snapshot(), to=request.sid)


@socketio.on("batch:ask")
def handle_batch_ask(payload: dict[str, Any]):
    """The return value is the acknowledgement; a tab that gets none resends the same generation_id."""
    payload = payload if isinstance(payload, dict) else {}
    question = str(payload.get("question") or "").strip()
    language = normalize_language(str(payload.get("language") or "en"))
    if payload.get("source") != "touch":
        return {"accepted": False, "reason": "invalid", "message": "VLM requests must originate from the touch screen"}
    if not question:
        return {"accepted": False, "reason": "invalid", "message": "A question is required"}
    generation_id = str(payload.get("generation_id") or uuid.uuid4())
    request_id = str(payload.get("request_id") or generation_id)
    return start_batch(generation_id, request_id, question, language, manual=True)


@socketio.on("batch:abort")
def handle_batch_abort(payload: dict[str, Any] | None = None):
    generation_id = str((payload or {}).get("generation_id") or "")
    with state_lock:
        # Stopped before its batch:ask arrived: refuse that ask when it does.
        if generation_id and generation_id not in recent_generations:
            remember_generation(generation_id, "aborted")
        with generation_lock:
            stop = generation_events.get(generation_id)
            if stop is not None:
                stop.set()
    # Stopping also ends auto mode; it would otherwise ask the next preset 3 s later.
    set_auto(False)


@socketio.on("auto:set")
def handle_auto_set(payload: dict[str, Any] | None = None):
    set_auto(bool((payload or {}).get("enabled")))


@socketio.on("auto:presets")
def handle_auto_presets(payload: dict[str, Any] | None = None):
    """The touch tab's preset questions in its language; auto mode asks these."""
    payload = payload or {}
    questions = [str(item) for item in payload.get("questions") or [] if str(item).strip()]
    language = normalize_language(str(payload.get("language") or "en"))
    with state_lock:
        changed = questions != auto_presets["questions"] or language != auto_presets["language"]
        if changed:
            auto_presets.update(language=language, questions=questions, index=0)
        waiting = auto_timer is None
    if changed or waiting:
        schedule_auto()


if __name__ == "__main__":
    logging.info("VLM gateway model=%s vllm=%s vision=%s concurrency=%s",
                 args.model, args.vllm_url, args.vision_url, args.max_concurrency)
    socketio.run(app, host=args.host, port=args.port, allow_unsafe_werkzeug=True)
