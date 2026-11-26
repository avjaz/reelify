"""Render one post folder: loop.wav, frame.png, reel*.mp4, caption.txt."""

import json
import subprocess
from fractions import Fraction
from pathlib import Path

from .audio import prepare_loop
from .config import Post, Template
from .frames import FrameRenderer, load_photo
from .metadata import TrackInfo, resolve
from .timing import SAMPLE_RATE


class RenderError(RuntimeError):
    pass


def caption_text(info: TrackInfo, tags: tuple[str, ...]) -> str:
    lines = [f"{info.artist} — {info.title}"]
    meta = " · ".join(v for v in (info.album, info.label, info.year) if v)
    if meta:
        lines.append(meta)
    if tags:
        lines += ["", " ".join(tags)]
    return "\n".join(lines) + "\n"


def encode(renderer: FrameRenderer, loop_wav: Path, samples: int, t: Template, out: Path) -> None:
    """Pipe frames into ffmpeg at a rational fps chosen so video length == audio length exactly."""
    n = max(1, round(samples / SAMPLE_RATE * t.fps))
    rate = Fraction(n * SAMPLE_RATE, samples)
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{t.width}x{t.height}",
        "-framerate", f"{rate.numerator}/{rate.denominator}", "-i", "pipe:0",
        "-i", str(loop_wav),
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-profile:v", "high",
        "-c:a", "aac", "-b:a", "256k", "-ar", str(SAMPLE_RATE),
        "-movflags", "+faststart",
        str(out),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for frame in renderer.frames(n):
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    stderr = proc.stderr.read().decode() if proc.stderr else ""
    if proc.wait() != 0:
        raise RenderError(f"ffmpeg encode failed:\n{stderr.strip()}")


def stream_durations(path: Path) -> dict[str, float]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(out)["streams"]}


def render_post(post: Post, t: Template, motions: list[str]) -> list[Path]:
    loop = prepare_loop(post.folder, post.audio, post.start, post.bpm)
    info = resolve(loop.tags, post.overrides)
    photo = load_photo(post.photo)
    (post.folder / "caption.txt").write_text(caption_text(info, post.tags))

    outputs: list[Path] = []
    for i, motion in enumerate(motions):
        renderer = FrameRenderer(photo, info, post.tags, t, motion)
        if i == 0:
            renderer.frame(0, 1).save(post.folder / "frame.png")
        out = post.folder / ("reel.mp4" if len(motions) == 1 else f"reel-{motion}.mp4")
        encode(renderer, loop.path, loop.samples, t, out)
        outputs.append(out)
    return outputs
