# reelify

Photo + 8 bars of a techno track → a seamlessly looping 9:16 Instagram Reel, with
artist / track / album · label · year / hashtags on screen and in `caption.txt`.
See [PLAN.md](PLAN.md) for the design.

## Setup

    brew install ffmpeg uv
    uv sync

## Use

Per track, in Traktor: check the beatgrid, set **hot cue 4** on the downbeat of the first
bar, and save the collection. reelify reads the start, the BPM (beatgrid, full precision) and
the file location from `collection.nml` — `~/Documents/Music/Traktor/`, else the newest
`~/Documents/Native Instruments/Traktor */` (override: `traktor_collection:` in `template.yaml`).

    cp -r posts/_example posts/2026-11-25-surgeon-floorshow   # add photo.jpg, edit post.yaml
    uv run reelify posts/2026-11-25-surgeon-floorshow          # one post
    uv run reelify posts                                        # all posts not yet rendered
    uv run reelify posts/... --compare                          # reel-drift.mp4 + reel-progress.mp4
    uv run reelify posts/... --motion progress --force

Outputs per folder: `reel.mp4`, `caption.txt` (paste into IG), `frame.png` (preview),
`loop.wav` + `loop.json` (the exact cut; lets you re-render with the drive unplugged).

Look and feel: put a `template.yaml` in `posts/` (or a post folder) overriding any field of
`Template` in `src/reelify/config.py` — fonts, sizes, colours, safe zones, motion.

## Tests

    uv run pytest
