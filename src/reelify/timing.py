"""Loop-length math and timestamp parsing."""

import re

SAMPLE_RATE = 48_000
BARS = 8
BEATS_PER_BAR = 4

_TIMESTAMP = re.compile(r"^(?:(\d+):)?(?:(\d+):)?(\d+(?:\.\d+)?)$")


def loop_seconds(bpm: float, bars: int = BARS, beats_per_bar: int = BEATS_PER_BAR) -> float:
    """Exact duration of `bars` bars at `bpm`."""
    if bpm <= 0:
        raise ValueError(f"bpm must be positive, got {bpm}")
    return bars * beats_per_bar * 60.0 / bpm


def loop_samples(bpm: float, bars: int = BARS, sample_rate: int = SAMPLE_RATE) -> int:
    """Loop length in whole samples (rounding error < half a sample)."""
    return round(loop_seconds(bpm, bars) * sample_rate)


def frame_aligned(bpm: float, fps: int, bars: int = BARS, sample_rate: int = SAMPLE_RATE) -> tuple[int, int]:
    """(frames, samples) for the whole number of video frames nearest to `bars` bars.

    At a standard fps each frame is a whole number of samples (48 kHz / 30 fps = 1600), so audio
    and video lengths match exactly with no fractional frame rate.
    """
    if sample_rate % fps:
        raise ValueError(f"fps {fps} must divide the sample rate {sample_rate}")
    frames = max(1, round(loop_seconds(bpm, bars) * fps))
    return frames, frames * (sample_rate // fps)


def parse_timestamp(value: str | int | float) -> float:
    """Parse '92.4', '1:32.400' or '0:01:32.4' into seconds."""
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError(f"timestamp must not be negative: {value}")
        return float(value)
    text = value.strip()
    match = _TIMESTAMP.match(text)
    if not match:
        raise ValueError(f"unrecognised timestamp {value!r} (use m:ss.mmm, h:mm:ss.mmm or seconds)")
    first, second, secs = match.groups()
    parts = [int(p) for p in (first, second) if p is not None]
    hours, minutes = ([0, 0] + parts)[-2:]
    seconds = float(secs)
    if parts and seconds >= 60:
        raise ValueError(f"seconds must be < 60 in {value!r}")
    if len(parts) == 2 and minutes >= 60:
        raise ValueError(f"minutes must be < 60 in {value!r}")
    return hours * 3600 + minutes * 60 + seconds
