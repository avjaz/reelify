"""Cut the 4-bar loop, fit it to a whole number of video frames, cache it (survives an unplugged drive).

Why the fit: Instagram re-encodes to a standard frame rate, so the loop must be exactly N frames
long at a standard fps. A whole number of bars rarely is, so the cut is resampled (tape-style speed change,
at most half a frame over the loop — ~0.25 %, a few cents of pitch) to exactly N frames of
samples. Every beat is still there; nothing is padded or chopped at the seam.
"""

import json
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from .metadata import read_tags
from .timing import SAMPLE_RATE, frame_aligned, loop_samples

FADE_SECONDS = 0.003


class AudioError(RuntimeError):
    pass


@dataclass(frozen=True)
class Loop:
    path: Path
    samples: int  # final length: a whole number of video frames
    source_samples: int  # exact bars before fitting
    tags: dict[str, str]

    @property
    def speed(self) -> float:
        """Playback speed factor applied by the fit (1.0 = untouched)."""
        return self.source_samples / self.samples


def cache_key(audio: Path, start: float, bpm: float, fps: int, preroll: float, bars: int) -> dict[str, object]:
    return {"audio": str(audio), "start": start, "bpm": bpm, "bars": bars, "fps": fps, "preroll": preroll,
            "sample_rate": SAMPLE_RATE, "v": 2}


def _wav_frames(path: Path) -> int:
    with wave.open(str(path)) as w:
        return w.getnframes()


def cached_key(folder: Path) -> dict[str, object] | None:
    loop_json = folder / "loop.json"
    if not (loop_json.is_file() and (folder / "loop.wav").is_file()):
        return None
    return json.loads(loop_json.read_text()).get("key")


def _ffmpeg(args: list[str], what: str) -> None:
    result = subprocess.run(["ffmpeg", "-v", "error", "-y", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise AudioError(f"ffmpeg failed {what}:\n{result.stderr.strip()}")


def prepare_loop(folder: Path, audio: Path, start: float, bpm: float, fps: int, preroll: float, bars: int) -> Loop:
    """Loop starts `preroll` s before the downbeat so the seam sits in the quiet tail, not on the kick."""
    loop_wav, loop_json = folder / "loop.wav", folder / "loop.json"
    key = cache_key(audio, start, bpm, fps, preroll, bars)
    exact = loop_samples(bpm, bars)
    _, target = frame_aligned(bpm, fps, bars)
    if loop_wav.is_file() and loop_json.is_file():
        cached = json.loads(loop_json.read_text())
        if cached.get("key") == key:
            return Loop(loop_wav, _wav_frames(loop_wav), exact, cached.get("tags", {}))

    if not audio.is_file():
        hint = " — is the drive connected?" if str(audio).startswith("/Volumes/") else ""
        raise AudioError(f"audio not found: {audio}{hint}")
    first = round((start - preroll) * SAMPLE_RATE)
    if first < 0:
        raise AudioError(f"start {start:.3f}s is too close to the beginning of the track for the pre-roll")

    # 1. Exact `bars` bars, sample-accurate.
    cut = folder / "loop-exact.wav"
    _ffmpeg(["-i", str(audio), "-vn", "-af",
             f"aresample={SAMPLE_RATE},atrim=start_sample={first}:end_sample={first + exact},asetpts=PTS-STARTPTS",
             "-ac", "2", "-c:a", "pcm_s16le", str(cut)], f"cutting {audio.name}")
    got = _wav_frames(cut)
    if got != exact:
        cut.unlink(missing_ok=True)
        raise AudioError(f"track ends before {bars} bars are complete (got {got} of {exact} samples) — check `start`")

    # 2. Resample to exactly `target` samples (= N video frames), then fade the edges.
    rate = round(SAMPLE_RATE * exact / target)
    fade_out_at = target / SAMPLE_RATE - FADE_SECONDS
    try:
        _fit(cut, loop_wav, rate, target, fade_out_at)
    finally:
        cut.unlink(missing_ok=True)
    if _wav_frames(loop_wav) != target:
        raise AudioError(f"fitted loop is {_wav_frames(loop_wav)} samples, expected {target}")

    tags = read_tags(audio)
    loop_json.write_text(json.dumps({"key": key, "samples": target, "exact_samples": exact, "tags": tags}, indent=2))
    return Loop(loop_wav, target, exact, tags)


def _fit(cut: Path, loop_wav: Path, rate: int, target: int, fade_out_at: float) -> None:
    _ffmpeg(["-i", str(cut), "-af", ",".join([
        f"asetrate={rate}", f"aresample={SAMPLE_RATE}:filter_size=64:phase_shift=10:cutoff=0.97",
        f"apad=whole_len={target}", f"atrim=end_sample={target}",
        f"afade=t=in:st=0:d={FADE_SECONDS}", f"afade=t=out:st={fade_out_at:.6f}:d={FADE_SECONDS}",
    ]), "-c:a", "pcm_s16le", str(loop_wav)], "fitting the loop to the frame grid")
