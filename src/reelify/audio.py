"""Cut the 4-bar loop sample-accurately, with a cache that survives an unplugged drive."""

import json
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from .metadata import read_tags
from .timing import SAMPLE_RATE, loop_samples

FADE_SECONDS = 0.003


class AudioError(RuntimeError):
    pass


@dataclass(frozen=True)
class Loop:
    path: Path
    samples: int
    tags: dict[str, str]

    @property
    def seconds(self) -> float:
        return self.samples / SAMPLE_RATE


def cache_key(audio: Path, start: float, bpm: float) -> dict[str, object]:
    return {"audio": str(audio), "start": start, "bpm": bpm, "sample_rate": SAMPLE_RATE}


def _wav_frames(path: Path) -> int:
    with wave.open(str(path)) as w:
        return w.getnframes()


def cached_key(folder: Path) -> dict[str, object] | None:
    loop_json = folder / "loop.json"
    if not (loop_json.is_file() and (folder / "loop.wav").is_file()):
        return None
    return json.loads(loop_json.read_text()).get("key")


def prepare_loop(folder: Path, audio: Path, start: float, bpm: float) -> Loop:
    loop_wav, loop_json = folder / "loop.wav", folder / "loop.json"
    key = cache_key(audio, start, bpm)
    if loop_wav.is_file() and loop_json.is_file():
        cached = json.loads(loop_json.read_text())
        if cached.get("key") == key:
            return Loop(loop_wav, _wav_frames(loop_wav), cached.get("tags", {}))

    if not audio.is_file():
        hint = " — is the drive connected?" if str(audio).startswith("/Volumes/") else ""
        raise AudioError(f"audio not found: {audio}{hint}")

    samples = loop_samples(bpm)
    first = round(start * SAMPLE_RATE)
    fade_out_at = samples / SAMPLE_RATE - FADE_SECONDS
    filters = ",".join([
        f"aresample={SAMPLE_RATE}",
        f"atrim=start_sample={first}:end_sample={first + samples}",
        "asetpts=PTS-STARTPTS",
        f"afade=t=in:st=0:d={FADE_SECONDS}",
        f"afade=t=out:st={fade_out_at:.6f}:d={FADE_SECONDS}",
    ])
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(audio), "-vn", "-af", filters,
         "-ac", "2", "-c:a", "pcm_s16le", str(loop_wav)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise AudioError(f"ffmpeg failed cutting {audio.name}:\n{result.stderr.strip()}")
    got = _wav_frames(loop_wav)
    if got != samples:
        loop_wav.unlink(missing_ok=True)
        raise AudioError(
            f"track ends before 4 bars are complete (got {got} of {samples} samples) — check `start`"
        )
    tags = read_tags(audio)
    loop_json.write_text(json.dumps({"key": key, "samples": samples, "tags": tags}, indent=2))
    return Loop(loop_wav, samples, tags)
