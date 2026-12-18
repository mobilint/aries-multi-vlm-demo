"""Benchmark and answer capture for the demo VLM path.

Sends the request the gateway sends (system instruction + one image + preset
task, streaming, temperature 0) for N images at once and records, per request,
the time to first token, end-to-end time and token counts. The answers are
kept, so the same run doubles as a quality review.

    python bench_vlm.py --frames frames --question "Is anyone carrying a bag?" \
        --concurrency 16 --rounds 2 --label 4b-default --out results

Images can be downscaled client-side with --max-side to emulate a smaller
frame. The server-side pixel budget is set through vLLM --mm-processor-kwargs.
"""
import argparse
import base64
import io
import json
import pathlib
import statistics
import sys
import threading
import time

import requests
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import prompting  # noqa: E402
from prompting import answer_match, build_prompt  # noqa: E402


def load_image(path, max_side, quality):
    image = Image.open(path).convert("RGB")
    if max_side and max(image.size) > max_side:
        scale = max_side / max(image.size)
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"), image.size


def one_request(url, model, question, image_data_url, max_tokens, result, extra_body=None, language="en"):
    instruction, task = build_prompt(question, language)
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": image_data_url}},
                {"type": "text", "text": task},
            ]},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0,
        "repetition_penalty": 1.1,
        "max_tokens": max_tokens,
    }
    if extra_body:
        body.update(extra_body)
    started = time.perf_counter()
    first = None
    text = []
    usage = None
    try:
        with requests.post(url, json=body, stream=True, timeout=900) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith(b"data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == b"[DONE]":
                    continue
                data = json.loads(raw)
                if data.get("usage"):
                    usage = data["usage"]
                choices = data.get("choices") or []
                delta = choices[0].get("delta", {}) if choices else {}
                content = delta.get("content")
                if content:
                    if first is None:
                        first = time.perf_counter()
                    text.append(content)
    except Exception as exc:
        result["error"] = str(exc)
    ended = time.perf_counter()
    result.update({
        "ttft_s": (first - started) if first else None,
        "e2e_s": ended - started,
        "answer": "".join(text).strip(),
        "verdict": answer_match(question, "".join(text).strip(), language),
        "prompt_tokens": (usage or {}).get("prompt_tokens"),
        "completion_tokens": (usage or {}).get("completion_tokens"),
    })


def percentile(values, p):
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/v1/chat/completions")
    parser.add_argument("--model", default=None, help="model id; default: first model the server lists")
    parser.add_argument("--frames", default="frames")
    parser.add_argument("--question", action="append", required=True)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--max-tokens", type=int, default=64)
    parser.add_argument("--max-side", type=int, default=None)
    parser.add_argument("--jpeg-quality", type=int, default=92)
    parser.add_argument("--language", default="en", choices=prompting.LANGUAGES, help="touch-screen language")
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", default="results")
    parser.add_argument("--warmup", type=int, default=1, help="warmup requests before measuring")
    parser.add_argument("--extra-body", default=None, help="JSON merged into every request body")
    parser.add_argument("--presets-json", default=None,
                        help="JSON file {English question: task} overriding the --language preset tasks for a prompt experiment")
    parser.add_argument("--force", action="store_true", help="overwrite an existing results/<label>.jsonl")
    args = parser.parse_args()
    if args.presets_json:
        overrides = json.loads(pathlib.Path(args.presets_json).read_text(encoding="utf-8"))
        # Overrides replace the tasks of the language under test. A key is an English preset question,
        # or, for ko/ja/zh, a new question in that language, which becomes a preset for this run.
        target = prompting.PRESETS if args.language == "en" else prompting.LOCALIZED_TASKS[args.language]
        for question, task in overrides.items():
            key = prompting.preset_key(question, args.language) or question.strip().lower()
            if args.language != "en" and prompting.preset_key(question, args.language) is None:
                prompting.PRESET_QUESTIONS[args.language][question.strip()] = key
            target[key] = task

    base = args.url.rsplit("/v1/", 1)[0]
    model = args.model
    if not model:
        try:
            model = requests.get(base + "/v1/models", timeout=30).json()["data"][0]["id"]
        except Exception as exc:
            raise SystemExit(f"cannot read a model id from {base}/v1/models ({exc}); is the server up? use --model") from exc
    frames = sorted(pathlib.Path(args.frames).glob("*.jpg"))
    if not frames:
        raise SystemExit(f"no frames in {args.frames}")
    images = {f.name: load_image(f, args.max_side, args.jpeg_quality) for f in frames}
    sizes = {s for _, s in images.values()}
    extra_body = json.loads(args.extra_body) if args.extra_body else None

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.label}.jsonl"
    if path.exists() and not args.force:
        raise SystemExit(f"{path} exists; pick another --label or pass --force")
    fh = None  # opened after the first warmup succeeds, so a dead server leaves no empty or truncated file
    written = 0
    for question in args.question:
        for f in frames[: args.warmup]:
            warm = {}
            one_request(args.url, model, question, images[f.name][0], args.max_tokens, warm, extra_body, args.language)
            if warm.get("error") or not warm.get("ttft_s"):
                raise SystemExit(f"warmup request failed: {warm.get('error') or 'no content streamed'}")
        for round_index in range(args.rounds):
            batch = [frames[(round_index * args.concurrency + i) % len(frames)] for i in range(args.concurrency)]
            results = [{"label": args.label, "model": model, "question": question, "language": args.language, "round": round_index,
                        "frame": f.name, "image_size": images[f.name][1]} for f in batch]
            threads = [threading.Thread(target=one_request, daemon=True,
                                        args=(args.url, model, question, images[f.name][0], args.max_tokens, r, extra_body, args.language))
                       for f, r in zip(batch, results)]
            wall = time.perf_counter()
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            wall = time.perf_counter() - wall
            if fh is None:
                fh = path.open("w", encoding="utf-8")
            for r in results:
                r["batch_wall_s"] = wall
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            fh.flush()
            written += len(results)
            ok = [r for r in results if r.get("ttft_s") and "error" not in r]
            errors = sorted({r["error"] for r in results if r.get("error")})
            if errors:
                print(f"[{args.label}] {len(results) - len(ok)}/{len(results)} requests failed: " + " | ".join(errors)[:300])
            if not ok:
                continue
            ttft = [r["ttft_s"] for r in ok]
            comp = sum(r.get("completion_tokens") or 0 for r in ok)
            tok_rate = f"{comp / wall:.1f}" if comp else "n/a (no usage)"
            print(f"[{args.label}] q={question[:28]!r} r{round_index} n={len(ok)}/{len(results)} "
                  f"ttft min={min(ttft):.2f}s p50={statistics.median(ttft):.2f}s p90={percentile(ttft, .9):.2f}s max={max(ttft):.2f}s "
                  f"| e2e max={max(r['e2e_s'] for r in ok):.2f}s wall={wall:.2f}s | out tok/s={tok_rate} "
                  f"| prompt_tok={ok[0].get('prompt_tokens')} sizes={sorted(sizes)}", flush=True)

    if fh is not None:
        fh.close()
    print(f"wrote {path} ({written} rows)")


if __name__ == "__main__":
    main()
