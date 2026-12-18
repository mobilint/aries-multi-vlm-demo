"""Extract evaluation frames from the demo videos.

Takes a few evenly spaced frames from every video under backend_vision/assets/video
so the VLM benchmark and quality review see the same 1280x720 frames the demo
sends (the frontend forwards the original camera frame, JPEG quality 92).

    python extract_frames.py --out frames --per-video 2
"""
import argparse
import pathlib
import subprocess


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--videos", default=str(pathlib.Path(__file__).resolve().parents[2] / "backend_vision/assets/video"))
    parser.add_argument("--out", default="frames")
    parser.add_argument("--per-video", type=int, default=2)
    args = parser.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    videos = sorted(pathlib.Path(args.videos).glob("*.mp4"))
    for video in videos:
        duration = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
            capture_output=True, text=True, check=True).stdout.strip())
        for i in range(args.per_video):
            t = duration * (i + 1) / (args.per_video + 1)
            target = out / f"{video.stem}_{i}.jpg"
            # -q:v 2 is roughly JPEG quality 92, what backend_vision uses for the source frame.
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video),
                            "-frames:v", "1", "-q:v", "2", str(target)], check=True)
            print(target.name)


if __name__ == "__main__":
    main()
