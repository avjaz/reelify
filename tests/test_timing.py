import pytest

from reelify.timing import frame_aligned, loop_samples, loop_seconds, parse_timestamp


@pytest.mark.parametrize(("bpm", "seconds"), [(128, 7.5), (140, 16 * 60 / 140), (120, 8.0), (139.5, 16 * 60 / 139.5)])
def test_four_bars_is_sixteen_beats(bpm: float, seconds: float) -> None:
    assert loop_seconds(bpm, 4) == pytest.approx(seconds)


def test_default_is_eight_bars() -> None:
    assert loop_seconds(140) == pytest.approx(2 * loop_seconds(140, 4))
    assert loop_seconds(128) == pytest.approx(15.0)


def test_140_bpm_is_not_6_77() -> None:
    assert loop_seconds(140, 4) == pytest.approx(6.857, abs=1e-3)


def test_loop_samples_rounds_to_nearest_sample() -> None:
    assert loop_samples(128, 4) == 360_000
    assert loop_samples(140, 4) == 329_143  # 329142.857…
    assert loop_samples(140) == 658_286  # 658285.714…


@pytest.mark.parametrize("bpm", [0, -128])
def test_bpm_must_be_positive(bpm: float) -> None:
    with pytest.raises(ValueError):
        loop_seconds(bpm)


@pytest.mark.parametrize(
    ("raw", "seconds"),
    [
        ("1:32.400", 92.4),
        ("92.4", 92.4),
        ("0:01:32.4", 92.4),
        ("1:00:00", 3600.0),
        (" 0:05 ", 5.0),
        (92.4, 92.4),
        (0, 0.0),
    ],
)
def test_parse_timestamp(raw: str | float, seconds: float) -> None:
    assert parse_timestamp(raw) == pytest.approx(seconds)


@pytest.mark.parametrize("raw", ["", "abc", "1:75", "1:60:00", "1.2.3", "-5", "1::2", -1])
def test_parse_timestamp_rejects_garbage(raw: str | float) -> None:
    with pytest.raises(ValueError):
        parse_timestamp(raw)


@pytest.mark.parametrize(
    ("bpm", "frames", "samples"),
    [(128, 225, 360_000), (140, 206, 329_600), (141.999741, 203, 324_800)],
)
def test_frame_aligned_is_whole_frames_of_whole_samples(bpm: float, frames: int, samples: int) -> None:
    assert frame_aligned(bpm, 30, 4) == (frames, samples)


def test_frame_aligned_eight_bars() -> None:
    assert frame_aligned(141.999741, 30) == (406, 649_600)


@pytest.mark.parametrize("bars", [4, 8])
@pytest.mark.parametrize("bpm", [120, 128, 132.5, 140, 141.999741, 145, 150])
def test_frame_fit_changes_speed_by_at_most_half_a_frame(bpm: float, bars: int) -> None:
    _, samples = frame_aligned(bpm, 30, bars)
    assert abs(samples - loop_samples(bpm, bars)) <= 800  # half a frame at 30 fps
    assert abs(samples / loop_samples(bpm, bars) - 1) < 0.0025


def test_fps_must_divide_sample_rate() -> None:
    with pytest.raises(ValueError):
        frame_aligned(140, 29)
