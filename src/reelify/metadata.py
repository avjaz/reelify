"""Track metadata: read tags with ffprobe, merge with post.yaml overrides."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class MetadataError(ValueError):
    pass


@dataclass(frozen=True)
class TrackInfo:
    artist: str
    title: str
    album: str | None = None
    label: str | None = None
    year: str | None = None


def read_tags(audio: Path) -> dict[str, str]:
    """Container + first-stream tags, keys lower-cased (container wins)."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", str(audio)],
        check=True, capture_output=True, text=True,
    ).stdout
    data = json.loads(out)
    tags: dict[str, str] = {}
    for stream in data.get("streams", [])[:1]:
        tags.update({k.lower(): str(v) for k, v in stream.get("tags", {}).items()})
    tags.update({k.lower(): str(v) for k, v in data.get("format", {}).get("tags", {}).items()})
    return tags


def _first(tags: Mapping[str, str], *keys: str) -> str | None:
    for key in keys:
        value = tags.get(key, "").strip()
        if value:
            return value
    return None


def _year(raw: str | None) -> str | None:
    if not raw:
        return None
    match = re.search(r"\b(\d{4})\b", raw)
    return match.group(1) if match else None


def resolve(tags: Mapping[str, str], overrides: Mapping[str, Any]) -> TrackInfo:
    """post.yaml values win; then track tags. Track artist is preferred over album artist."""
    lowered = {k.lower(): v for k, v in tags.items()}

    def pick(field: str, *keys: str) -> str | None:
        override = overrides.get(field)
        if override is not None and str(override).strip():
            return str(override).strip()
        return _first(lowered, *keys)

    artist = pick("artist", "artist", "album_artist", "albumartist")
    title = pick("title", "title")
    missing = [name for name, value in (("artist", artist), ("title", title)) if not value]
    if missing:
        raise MetadataError(f"no {' or '.join(missing)} in the audio tags — set it in post.yaml")
    year_override = overrides.get("year")
    return TrackInfo(
        artist=artist,  # type: ignore[arg-type]
        title=title,  # type: ignore[arg-type]
        album=pick("album", "album"),
        label=pick("label", "label", "publisher", "organization"),
        year=str(year_override).strip() if year_override else _year(_first(lowered, "date", "year", "originaldate")),
    )
