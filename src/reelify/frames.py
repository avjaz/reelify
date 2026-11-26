"""Compose the 9:16 frame: blurred background, photo, text block, optional motion."""

import math
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .config import Template
from .metadata import TrackInfo


@dataclass(frozen=True)
class TextLine:
    text: str
    font: ImageFont.FreeTypeFont
    opacity: float


@dataclass(frozen=True)
class Layout:
    photo_box: tuple[int, int, int, int]  # left, top, width, height
    lines: list[TextLine]
    text_top: int


def load_photo(path: Path) -> Image.Image:
    with Image.open(path) as img:
        return ImageOps.exif_transpose(img).convert("RGB")


def _width(text: str, font: ImageFont.FreeTypeFont) -> float:
    return font.getlength(text)


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_width: int, sep: str = " ") -> list[str]:
    """Greedy wrap, breaking only at `sep` (so 'Album · Label · Year' never strands a dot)."""
    lines: list[str] = []
    current = ""
    for word in (w.strip() for w in text.split(sep) if w.strip()):
        candidate = f"{current}{sep}{word}" if current else word
        if current and _width(candidate, font) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    return lines + ([current] if current else [])


def _fit(text: str, font_path: str, size: int, min_size: int, max_width: int) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Shrink to fit one line, down to min_size; wrap beyond that."""
    for s in range(size, min_size - 1, -2):
        font = ImageFont.truetype(font_path, s)
        if _width(text, font) <= max_width:
            return font, [text]
    font = ImageFont.truetype(font_path, min_size)
    return font, _wrap(text, font, max_width)


def _text_lines(info: TrackInfo, tags: tuple[str, ...], t: Template, max_width: int) -> list[TextLine]:
    lines: list[TextLine] = []
    font, rows = _fit(info.artist.upper(), t.font_bold, t.artist_size, t.min_size, max_width)
    lines += [TextLine(r, font, 1.0) for r in rows]
    font, rows = _fit(info.title, t.font_regular, t.title_size, min(t.min_size, t.title_size), max_width)
    lines += [TextLine(r, font, 1.0) for r in rows]
    meta = " · ".join(v for v in (info.album, info.label, info.year) if v)
    if meta:
        font = ImageFont.truetype(t.font_regular, t.meta_size)
        lines += [TextLine(r, font, t.secondary_opacity) for r in _wrap(meta, font, max_width, " · ")]
    if tags:
        font = ImageFont.truetype(t.font_regular, t.tags_size)
        lines += [TextLine(r, font, t.secondary_opacity) for r in _wrap(" ".join(tags), font, max_width)]
    return lines


def _line_height(line: TextLine) -> int:
    ascent, descent = line.font.getmetrics()
    return ascent + descent


def _block_height(lines: list[TextLine], t: Template) -> int:
    return sum(_line_height(line) for line in lines) + t.line_gap * (len(lines) - 1)


def layout(photo_size: tuple[int, int], info: TrackInfo, tags: tuple[str, ...], t: Template) -> Layout:
    aspect = photo_size[0] / photo_size[1]
    pw = round(t.width * t.photo_width)
    left = (t.width - pw) // 2
    lines = _text_lines(info, tags, t, t.width - left - t.safe_right)
    text_h = _block_height(lines, t)
    available = t.height - t.safe_top - t.safe_bottom - t.gap - text_h
    ph = round(pw / aspect)
    if ph > available:
        ph = available
        pw = round(ph * aspect)
    left = (t.width - pw) // 2
    # Text is aligned to the photo's left edge; re-wrap if the photo got narrower.
    lines = _text_lines(info, tags, t, t.width - left - t.safe_right)
    text_h = _block_height(lines, t)
    stack = ph + t.gap + text_h
    top = t.safe_top + max(0, (t.height - t.safe_top - t.safe_bottom - stack) // 2)
    return Layout((left, top, pw, ph), lines, top + ph + t.gap)


def _background(photo: Image.Image, t: Template) -> Image.Image:
    small = ImageOps.fit(photo, (t.width // 4, t.height // 4), Image.Resampling.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(t.background_blur))
    small = ImageEnhance.Brightness(small).enhance(t.background_brightness)
    return small.resize((t.width, t.height), Image.Resampling.BICUBIC)


def _draw_text(base: Image.Image, lay: Layout, t: Template) -> Image.Image:
    rgb = ImageColor.getrgb(t.color)[:3]
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    x, y = lay.photo_box[0], lay.text_top
    for line in lay.lines:
        ascent, _ = line.font.getmetrics()
        draw.text((x, y + ascent), line.text, font=line.font, fill=(*rgb, round(255 * line.opacity)), anchor="ls")
        y += _line_height(line) + t.line_gap
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


class FrameRenderer:
    """Renders frame i of n; motion completes exactly one cycle over n frames."""

    def __init__(self, photo: Image.Image, info: TrackInfo, tags: tuple[str, ...], t: Template, motion: str):
        self.t, self.motion = t, motion
        self.layout = layout(photo.size, info, tags, t)
        left, top, pw, ph = self.layout.photo_box
        self.base = _draw_text(_background(photo, t), self.layout, t)
        self.still = photo.resize((pw, ph), Image.Resampling.LANCZOS)
        # Drift source: oversampled by the max zoom (stays sharp) and widened by the pan room.
        self.q = 1 + t.drift_zoom
        s = 1 + 2 * t.drift_pan
        self.source = photo.resize((round(pw * s * self.q), round(ph * s * self.q)), Image.Resampling.LANCZOS) \
            if motion == "drift" else self.still

    def _drift_photo(self, phase: float) -> Image.Image:
        """Zoom 1 -> 1+drift_zoom -> 1 with a sideways sway; identical at phase 0 and 1."""
        _, _, pw, ph = self.layout.photo_box
        sw, sh = self.source.size
        zoom = 1 + self.t.drift_zoom * (1 - math.cos(2 * math.pi * phase)) / 2
        win_w, win_h = pw * self.q / zoom, ph * self.q / zoom
        cx = sw / 2 + math.sin(2 * math.pi * phase) * self.t.drift_pan * pw * self.q
        cy = sh / 2
        box = (cx - win_w / 2, cy - win_h / 2, cx + win_w / 2, cy + win_h / 2)
        return self.source.resize((pw, ph), Image.Resampling.BICUBIC, box=box)

    def _draw_progress(self, frame: Image.Image, phase: float) -> None:
        left, top, pw, ph = self.layout.photo_box
        rgb = ImageColor.getrgb(self.t.color)[:3]
        y = top + ph + self.t.gap // 2 - self.t.progress_height // 2
        h = self.t.progress_height
        overlay = Image.new("RGBA", (pw, h + 16), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        draw.rectangle((0, 8, pw - 1, 8 + h - 1), fill=(*rgb, 60))
        draw.rectangle((0, 8, round(pw * phase), 8 + h - 1), fill=(*rgb, 255))
        for bar in range(5):  # tick at each bar line
            x = min(round(pw * bar / 4), pw - 2)
            draw.rectangle((x, 0, x + 1, h + 15), fill=(*rgb, 150))
        frame.paste(overlay, (left, y - 8), overlay)

    def frame(self, i: int, n: int) -> Image.Image:
        phase = i / n
        left, top, _, _ = self.layout.photo_box
        frame = self.base.copy()
        photo = self._drift_photo(phase) if self.motion == "drift" else self.still
        frame.paste(photo, (left, top))
        if self.motion == "progress":
            self._draw_progress(frame, phase)
        return frame

    def frames(self, n: int) -> Iterator[Image.Image]:
        for i in range(n):
            yield self.frame(i, n)
