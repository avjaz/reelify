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
    text_left: int
    text_top: int
    progress_box: tuple[int, int, int]  # left, centre y, width
    gradient: bool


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
    return (_fill if t.layout == "fill" else _framed)(photo_size[0] / photo_size[1], info, tags, t)


CROP_ASPECTS = {"square": 1.0, "feed": 5 / 4}  # height / width of IG's centred crops


def feed_crop(t: Template, anchor: str = "feed") -> int:
    """Pixels Instagram cuts from the top and bottom of a 9:16 Reel: 4:5 (mobile feed) or 1:1 (desktop feed)."""
    return max(0, (t.height - round(t.width * CROP_ASPECTS[anchor])) // 2)


def _fill(aspect: float, info: TrackInfo, tags: tuple[str, ...], t: Template) -> Layout:
    """Photo edge to edge from the top (cropped only if taller than 9:16); text bottom-anchored over a gradient."""
    lines = _text_lines(info, tags, t, t.width - t.text_margin - t.safe_right)
    if t.text_anchor in ("edge", *CROP_ASPECTS):
        # Measure to the ink of the last line, so the bottom gap visually equals the left margin.
        # square/feed: measured from the bottom of IG's centred 1:1 / 4:5 crop, so nothing is cut off there.
        last = lines[-1]
        _, descent = last.font.getmetrics()
        ink_below = max(0, last.font.getbbox(last.text, anchor="ls")[3])
        bottom = t.height - (feed_crop(t, t.text_anchor) if t.text_anchor != "edge" else 0)
        text_top = bottom - t.text_margin - (_block_height(lines, t) - descent + ink_below)
    else:
        text_top = t.height - t.safe_bottom - _block_height(lines, t)
    ph = t.height if t.photo_fit == "cover" else min(t.height, round(t.width / aspect))
    progress = (t.text_margin, text_top - t.gap // 2, t.width - t.text_margin - t.safe_right)
    return Layout((0, 0, t.width, ph), lines, t.text_margin, text_top, progress, gradient=True)


def _framed(aspect: float, info: TrackInfo, tags: tuple[str, ...], t: Template) -> Layout:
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
    return Layout((left, top, pw, ph), lines, left, top + ph + t.gap, (left, top + ph + t.gap // 2, pw), gradient=False)


def _background(photo: Image.Image, t: Template) -> Image.Image:
    small = ImageOps.fit(photo, (t.width // 4, t.height // 4), Image.Resampling.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(t.background_blur))
    small = ImageEnhance.Brightness(small).enhance(t.background_brightness)
    return small.resize((t.width, t.height), Image.Resampling.BICUBIC)


def _overlay(lay: Layout, t: Template) -> tuple[Image.Image, int]:
    """Gradient + text as one RGBA strip (and its y), pasted over each frame after the photo."""
    y0 = max(0, lay.text_top - t.gradient_height) if lay.gradient else lay.text_top
    overlay = Image.new("RGBA", (t.width, t.height - y0), (0, 0, 0, 0))
    if lay.gradient:
        ramp = lay.text_top - y0
        alpha = [round(255 * t.gradient_opacity * min(1.0, y / ramp) ** 1.5) if ramp else 0 for y in range(overlay.height)]
        mask = Image.new("L", (1, overlay.height))
        mask.putdata(alpha)
        shade = Image.new("RGBA", overlay.size, (0, 0, 0, 255))
        shade.putalpha(mask.resize(overlay.size))
        overlay = shade
    text = Image.new("RGBA", overlay.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(text)
    rgb = ImageColor.getrgb(t.color)[:3]
    y = lay.text_top - y0
    for line in lay.lines:
        ascent, _ = line.font.getmetrics()
        draw.text((lay.text_left, y + ascent), line.text, font=line.font,
                  fill=(*rgb, round(255 * line.opacity)), anchor="ls")
        y += _line_height(line) + t.line_gap
    return Image.alpha_composite(overlay, text), y0


class FrameRenderer:
    """Renders frame i of n; motion completes exactly one cycle over n frames."""

    def __init__(self, photo: Image.Image, info: TrackInfo, tags: tuple[str, ...], t: Template, motion: str):
        self.t, self.motion = t, motion
        self.layout = layout(photo.size, info, tags, t)
        left, top, pw, ph = self.layout.photo_box
        self.base = _background(photo, t)
        self.overlay, self.overlay_y = _overlay(self.layout, t)
        self.still = ImageOps.fit(photo, (pw, ph), Image.Resampling.LANCZOS)
        self.mask = None
        if self.layout.gradient and top + ph < t.height and t.feather > 0:
            ramp = [255] * max(0, ph - t.feather) + [round(255 * (1 - k / t.feather)) for k in range(min(ph, t.feather))]
            column = Image.new("L", (1, ph))
            column.putdata(ramp)
            self.mask = column.resize((pw, ph))
        # Drift source: oversampled by the max zoom (stays sharp) and widened by the pan room.
        self.q = 1 + t.drift_zoom
        s = 1 + 2 * t.drift_pan
        self.source = ImageOps.fit(photo, (round(pw * s * self.q), round(ph * s * self.q)), Image.Resampling.LANCZOS) \
            if motion == "drift" else self.still

    def _drift_photo(self, phase: float) -> Image.Image:
        """Zoom 1 -> 1+drift_zoom -> 1 with a sideways sway; identical and at rest at phase 0 and 1."""
        _, _, pw, ph = self.layout.photo_box
        sw, sh = self.source.size
        # Both curves have zero velocity at phase 0/1, so the loop point is a moment of stillness:
        # a stall in Instagram's player there looks like a held frame, not a jump.
        ease = (1 - math.cos(2 * math.pi * phase)) / 2  # 0 -> 1 -> 0
        zoom = 1 + self.t.drift_zoom * ease
        win_w, win_h = pw * self.q / zoom, ph * self.q / zoom
        cx = sw / 2 + math.sin(2 * math.pi * phase) * ease * self.t.drift_pan * pw * self.q
        cy = sh / 2
        box = (cx - win_w / 2, cy - win_h / 2, cx + win_w / 2, cy + win_h / 2)
        return self.source.resize((pw, ph), Image.Resampling.BICUBIC, box=box)

    def _draw_progress(self, frame: Image.Image, phase: float) -> None:
        left, cy, pw = self.layout.progress_box
        rgb = ImageColor.getrgb(self.t.color)[:3]
        h = self.t.progress_height
        y = cy - h // 2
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
        frame.paste(photo, (left, top), self.mask)
        frame.paste(self.overlay, (0, self.overlay_y), self.overlay)
        if self.motion == "progress":
            self._draw_progress(frame, phase)
        return frame

    def frames(self, n: int) -> Iterator[Image.Image]:
        for i in range(n):
            yield self.frame(i, n)
