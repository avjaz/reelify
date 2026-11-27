"""post.yaml and template.yaml loading."""

from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

import yaml

from .timing import parse_timestamp

FONTS = Path(__file__).parent / "fonts"
MOTIONS = ("drift", "progress", "none")
LAYOUTS = ("fill", "framed")
PHOTO_SUFFIXES = (".jpg", ".jpeg", ".png")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Template:
    width: int = 1080
    height: int = 1920
    fps: int = 30  # must divide 48000 (24, 25, 30, 50, 60); IG's native rate is 30
    bars: int = 8  # loop length in 4/4 bars (8 at 140 BPM ≈ 13.7 s)
    preroll_ms: float = 20.0  # loop starts this long before the downbeat: seam lands before the kick
    motion: str = "drift"
    layout: str = "fill"  # fill: full-width photo from the top, text over a gradient; framed: inset photo
    photo_fit: str = "cover"  # fill layout: width = full width, no crop; cover = whole frame, sides cropped
    feather: int = 160  # fill/width: fade the photo's bottom edge into the background
    text_margin: int = 64  # fill layout: text inset from the left edge (and bottom edge, when anchored to it)
    text_anchor: str = "square"  # fill layout: square = text_margin inside IG's 1:1 desktop-feed crop (safe everywhere); feed = inside the 4:5 mobile-feed crop; edge = above the frame bottom; safe = above IG's caption zone
    gradient_height: int = 420  # fill layout: fade-in height above the text block
    gradient_opacity: float = 0.75
    # Instagram UI keep-clear zones (px)
    safe_top: int = 200
    safe_bottom: int = 400
    safe_right: int = 160
    photo_width: float = 0.75  # fraction of frame width, shrinks further if text needs room
    gap: int = 56  # photo -> text
    background_blur: int = 14
    background_brightness: float = 0.4
    font_bold: str = str(FONTS / "JetBrainsMono-Bold.ttf")
    font_regular: str = str(FONTS / "JetBrainsMono-Regular.ttf")
    color: str = "#FFFFFF"
    secondary_opacity: float = 0.6
    artist_size: int = 48
    title_size: int = 34
    meta_size: int = 24
    tags_size: int = 22
    min_size: int = 30  # artist/title shrink to this before wrapping
    line_gap: int = 12
    drift_zoom: float = 0.08
    drift_pan: float = 0.02  # fraction of photo width
    progress_height: int = 4
    traktor_collection: str | None = None  # default: auto-discover


@dataclass(frozen=True)
class Post:
    folder: Path
    photo: Path
    audio: Path  # absolute path, or a bare file name looked up in Traktor
    start: float | None  # None -> Traktor hot cue `cue`
    bpm: float | None  # None -> Traktor beatgrid
    cue: int = 4
    tags: tuple[str, ...] = ()
    overrides: dict[str, Any] = field(default_factory=dict)
    motion: str | None = None


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping at the top level")
    return data


def template_paths(folder: Path) -> list[Path]:
    return [p for p in (folder.parent / "template.yaml", folder / "template.yaml") if p.is_file()]


def load_template(folder: Path) -> Template:
    """Defaults, then posts/template.yaml, then <post>/template.yaml."""
    template = Template()
    known = {f.name for f in fields(Template)}
    for path in template_paths(folder):
        data = _read_yaml(path)
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"{path}: unknown keys {sorted(unknown)}")
        for key in ("font_bold", "font_regular"):
            if key in data:
                data[key] = str((path.parent / Path(data[key]).expanduser()).resolve())
        template = replace(template, **data)
    if template.photo_fit not in ("width", "cover"):
        raise ConfigError(f"photo_fit must be width or cover, got {template.photo_fit!r}")
    if template.text_anchor not in ("square", "feed", "edge", "safe"):
        raise ConfigError(f"text_anchor must be square, feed, edge or safe, got {template.text_anchor!r}")
    if template.bars < 1:
        raise ConfigError(f"bars must be at least 1, got {template.bars}")
    if 48_000 % template.fps:
        raise ConfigError(f"fps must divide 48000 (24, 25, 30, 50, 60), got {template.fps}")
    if template.layout not in LAYOUTS:
        raise ConfigError(f"layout must be one of {LAYOUTS}, got {template.layout!r}")
    if template.motion not in MOTIONS:
        raise ConfigError(f"motion must be one of {MOTIONS}, got {template.motion!r}")
    return template


def _find_photo(folder: Path, name: str | None) -> Path:
    if name:
        photo = folder / Path(name).expanduser()
        if not photo.is_file():
            raise ConfigError(f"photo not found: {photo}")
        return photo
    candidates = sorted(p for p in folder.iterdir() if p.suffix.lower() in PHOTO_SUFFIXES and p.stem != "frame")
    if len(candidates) != 1:
        found = ", ".join(p.name for p in candidates) or "none"
        raise ConfigError(f"{folder}: expected exactly one photo (found {found}) — or set `photo:` in post.yaml")
    return candidates[0]


def _hashtag(tag: Any) -> str:
    text = str(tag).strip().lstrip("#").replace(" ", "")
    if not text:
        raise ConfigError(f"empty hashtag in {tag!r}")
    return f"#{text}"


def load_post(folder: Path) -> Post:
    path = folder / "post.yaml"
    data = _read_yaml(path)
    if "audio" not in data:
        raise ConfigError(f"{path}: missing `audio`")
    try:
        start = parse_timestamp(data["start"]) if data.get("start") is not None else None
        bpm = float(data["bpm"]) if data.get("bpm") is not None else None
        cue = int(data.get("cue", 4))
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if bpm is not None and bpm <= 0:
        raise ConfigError(f"{path}: bpm must be positive")
    if not 1 <= cue <= 8:
        raise ConfigError(f"{path}: cue must be a Traktor hot cue number 1-8")
    raw_tags = data.get("tags") or []
    if isinstance(raw_tags, str):
        raw_tags = raw_tags.split()
    tags = ([data["photo_tag"]] if data.get("photo_tag") else []) + list(raw_tags)
    motion = data.get("motion")
    if motion is not None and motion not in MOTIONS:
        raise ConfigError(f"{path}: motion must be one of {MOTIONS}")
    return Post(
        folder=folder,
        photo=_find_photo(folder, data.get("photo")),
        audio=Path(str(data["audio"])).expanduser(),
        start=start,
        bpm=bpm,
        cue=cue,
        tags=tuple(dict.fromkeys(_hashtag(t) for t in tags)),
        overrides={k: data[k] for k in ("artist", "title", "album", "label", "year") if k in data},
        motion=motion,
    )
