"""reelify <post-folder | posts-folder> [--force] [--motion M | --compare]"""

import argparse
import shutil
import sys
from pathlib import Path

from .config import MOTIONS, load_post, load_template, template_paths
from .audio import cached_key
from .render import render_post, resolve_source, stream_durations
from .timing import loop_seconds

COMPARE = ["drift", "progress"]


def post_folders(target: Path) -> list[Path]:
    if (target / "post.yaml").is_file():
        return [target]
    return sorted(
        p for p in target.iterdir()
        if p.is_dir() and not p.name.startswith(("_", ".")) and (p / "post.yaml").is_file()
    )


def output_names(motions: list[str]) -> list[str]:
    return ["reel.mp4"] if len(motions) == 1 else [f"reel-{m}.mp4" for m in motions]


def up_to_date(folder: Path, photo: Path, motions: list[str], key: dict[str, object]) -> bool:
    """Outputs exist, are newer than the inputs, and were cut from the same audio/start/bpm."""
    outs = [folder / name for name in output_names(motions)]
    if not all(o.is_file() for o in outs) or cached_key(folder) != key:
        return False
    inputs = [folder / "post.yaml", photo, *template_paths(folder)]
    return max(p.stat().st_mtime for p in inputs) < min(o.stat().st_mtime for o in outs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reelify", description="Photo + 4-bar loop -> looping Instagram Reel")
    parser.add_argument("target", type=Path, help="a post folder, or a folder of post folders")
    parser.add_argument("--force", action="store_true", help="re-render even if up to date")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--motion", choices=MOTIONS, help="override template/post motion")
    group.add_argument("--compare", action="store_true", help="render reel-drift.mp4 and reel-progress.mp4")
    args = parser.parse_args(argv)

    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        print(f"error: {', '.join(missing)} not found — brew install ffmpeg", file=sys.stderr)
        return 2
    target = args.target.expanduser()
    if not target.is_dir():
        print(f"error: {target} is not a folder", file=sys.stderr)
        return 2
    folders = post_folders(target)
    if not folders:
        print(f"error: no post.yaml in {target} or its subfolders", file=sys.stderr)
        return 2

    failed = 0
    for folder in folders:
        try:
            post = load_post(folder)
            template = load_template(folder)
            motions = COMPARE if args.compare else [args.motion or post.motion or template.motion]
            src = resolve_source(post, template)
            if not args.force and up_to_date(folder, post.photo, motions, src.key):
                print(f"·  {folder.name}: up to date")
                continue
            outputs, speed = render_post(post, template, motions, src)
            for out in outputs:
                d = stream_durations(out)
                print(f"✓  {folder.name}/{out.name}  "
                      f"start {src.start:.3f}s, {src.bars} bars = {loop_seconds(src.bpm, src.bars):.3f}s @ {src.bpm:g} BPM ({src.origin}); "
                      f"fitted to {d.get('video', 0):.4f}s @ {template.fps} fps, speed {(speed - 1) * 100:+.2f}%  "
                      f"(video {d.get('video', 0):.4f}s / audio {d.get('audio', 0):.4f}s)")
        except Exception as exc:  # report and continue the batch
            failed += 1
            print(f"✗  {folder.name}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
