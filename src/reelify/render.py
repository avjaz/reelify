"""Render one post folder: loop.wav, frame.png, reel*.mp4, caption.txt."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .audio import cache_key, prepare_loop
from .config import Post, Template
from .traktor import TraktorError, find_collection, find_track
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
    """Pipe frames into ffmpeg at a standard fps; the loop is a whole number of frames, so lengths match."""
    n, remainder = divmod(samples * t.fps, SAMPLE_RATE)
    if remainder:
        raise RenderError(f"loop of {samples} samples is not a whole number of frames at {t.fps} fps")
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{t.width}x{t.height}",
        "-framerate", str(t.fps), "-i", "pipe:0",
        "-i", str(loop_wav),
        "-map", "0:v", "-map", "1:a",
        # crf 12 (high quality) shrinks the keyframe "pop" where the loop restarts
        "-c:v", "libx264", "-preset", "slow", "-crf", "12", "-pix_fmt", "yuv420p", "-profile:v", "high",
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


@dataclass(frozen=True)
class Source:
    audio: Path
    start: float
    bpm: float
    fallback_tags: dict[str, str]  # Traktor's artist/title, used when the file tags lack them
    origin: str  # human-readable: where start/bpm came from
    fps: int
    preroll: float
    bars: int

    @property
    def key(self) -> dict[str, object]:
        return cache_key(self.audio, self.start, self.bpm, self.fps, self.preroll, self.bars)


def resolve_source(post: Post, t: Template) -> Source:
    """post.yaml start/bpm win; anything missing comes from Traktor (hot cue `cue`, beatgrid BPM)."""
    needs_traktor = post.start is None or post.bpm is None or not post.audio.is_absolute()
    try:
        track = find_track(find_collection(t.traktor_collection), post.audio)
    except TraktorError:
        if needs_traktor:
            raise
        track = None
    audio = post.audio if post.audio.is_absolute() else track.path  # type: ignore[union-attr]
    start, bpm, origin = post.start, post.bpm, []
    if start is None:
        assert track is not None
        if post.cue not in track.hotcues:
            raise RenderError(
                f"no hot cue {post.cue} on {audio.name} in Traktor — set it on the downbeat and save "
                "the collection, or give `start:` in post.yaml"
            )
        start = track.hotcues[post.cue]
        origin.append(f"hot cue {post.cue}")
    if bpm is None:
        if track is None or not track.bpm:
            raise RenderError(f"Traktor has no BPM for {audio.name} — analyse it, or give `bpm:` in post.yaml")
        bpm = track.bpm
        origin.append("Traktor grid BPM")
    return Source(audio, start, bpm, track.tags() if track else {}, " + ".join(origin) or "post.yaml",
                  t.fps, t.preroll_ms / 1000, t.bars)


def render_post(post: Post, t: Template, motions: list[str], src: Source) -> tuple[list[Path], float]:
    """Returns the outputs and the loop's speed factor (1.0 = untouched)."""
    loop = prepare_loop(post.folder, src.audio, src.start, src.bpm, src.fps, src.preroll, src.bars)
    info = resolve({**src.fallback_tags, **loop.tags}, post.overrides)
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
    return outputs, loop.speed
