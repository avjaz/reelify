# reelify — plan

Turn a phone photo + a 4-bar cut of a techno track into a seamlessly looping Instagram Reel
that shows off the record. Uploading stays manual: the tool produces `reel.mp4` + `caption.txt`.

## Decisions

| # | Topic | Decision |
|---|-------|----------|
| 1 | Purpose | Content creation, not uploading. Template: photo + track snippet + text. |
| 2 | Audio cut | User supplies the downbeat timestamp; tool cuts exactly `bars` bars of 4/4 from there (default **8** = 32 beats; was 4 until the first post felt too short). Decimal BPM allowed. |
| 3 | Length | One pass = the whole Reel. `bars × 4 × 60 / bpm` s; 8 bars at 140 BPM → 13.71 s (4 bars felt too short on IG). `bars:` in `template.yaml`. |
| 4 | Framing | 1080×1920. **Fill layout**: photo covers the whole frame (`photo_fit: cover`, ~12 % trimmed per side for 3:4 shots); text over a dark gradient above IG's caption zone. `photo_fit: width` (full width, no crop, feathered into blur) and `layout: framed` (original inset look) remain options. |
| 5 | Text | On screen **and** in `caption.txt` (pasted into the IG caption so it is searchable). |
| 6 | Input | One folder per post with `photo.jpg` + `post.yaml`. Values in `post.yaml` override audio tags. |
| 6b | Metadata | Artist / title / album / year from the file tags via `ffprobe` (track artist preferred over album artist). Label is a `post.yaml` field (falls back to label/publisher tags). Missing artist/title fails loudly. |
| 7 | On-screen text | **ARTIST** / Track / `Album · Label · Year` / `#tags`, bottom-left over the gradient, 64 px from the left edge and 64 px above the bottom of IG's **1:1 desktop-feed crop** (`text_anchor: square`, measured to the glyph ink) — inside every IG view. `feed` (4:5 mobile crop, cut the tags on desktop), `edge`, `safe` remain. |
| 8 | Stack | Python 3 + Pillow (frames, text) + ffmpeg/ffprobe (audio cut, encode), run with `uv`. Light typing, tests for duration math, timestamp parsing, tag fallback only. |
| 9 | Type | JetBrains Mono (Bold artist, Regular rest), white, secondary lines ~60 % opacity. Sizes 48 / 34 / 24 / 22 px (reduced ~30 % after first real post). Configurable in `template.yaml`. |
| 10 | Motion | **`drift`** (slow zoom + sway that returns to start) is the default, chosen after comparing on a real post. `progress` and `none` remain available. |
| 11 | Workflow | `reelify <post-folder | posts-folder>`; batch skips up-to-date folders, `--force` re-renders. Audio is a path to the library on an external drive. |
| 12 | Start + BPM from Traktor | Start = **hot cue 4** (set on the downbeat in Traktor, snap on), read from `collection.nml`; `cue:` overrides the number. BPM from the Traktor beatgrid (full precision). A precise `start:` / `bpm:` in `post.yaml` still wins. Whole-second Traktor timestamps are too coarse (a beat at 140 BPM is 0.43 s). |
| 13 | Traktor collection location | Music stays on the LaCie; `collection.nml` lives on the laptop. Auto-discovered: `~/Documents/Music/Traktor/collection.nml`, else the newest `~/Documents/Native Instruments/Traktor */collection.nml`. `traktor_collection:` in `template.yaml` overrides. The old-laptop collection on the LaCie is ignored — tracks are re-imported fresh. |

## Seamless-loop details

Revised after the first real upload (audio glitch, drift glitch, text cropped in the feed):

- Audio decoded at 48 kHz and cut with `atrim` by **sample index**: exactly `bars` × 4 beats.
- **Pre-roll 20 ms**: the loop starts just before the downbeat, so the seam sits in the quiet tail
  and the kick's attack is never at the file edge (IG's re-encode can trim/prime the start).
- **Frame-grid fit**: standard **30 fps** (IG's native rate — no rate conversion on their side).
  The cut is resampled to the nearest whole number of frames (48 kHz / 30 = 1600 samples per
  frame), a tape-style speed change of ≤ half a frame (~0.25 %, a few cents). Audio and video
  lengths are then identical, with no padding or chopped beats at the seam.
- 3 ms fade in/out so the seam cannot click.
- **Motion at rest at the seam**: drift zoom and sway both ease to zero velocity at the loop point,
  so a stall in IG's player looks like a held frame, not a jump.
- **Encode at CRF 12**: shrinks the keyframe "pop" (first frame is an I-frame, last is the end of
  a long P/B chain; their grain differs). CRF 18 → 12 cut it by a third; lower has poor returns.
- **Text inside the feed crops**: IG shows Reels as 4:5 in the mobile feed (285 px cut top and
  bottom) and ~1:1 in the desktop feed (420 px cut). Second upload lost the meta + tags on desktop,
  so `text_anchor: square` (default) keeps the text 64 px inside the 1:1 crop (`feed` / `edge` / `safe` remain).
- IG's own player is not gapless; some hitch on replay is outside our control.

## Folder layout

```
posts/
  template.yaml                     ← optional, overrides look for all posts
  2026-11-25-surgeon-floorshow/
    photo.jpg
    post.yaml
    loop.wav      (generated — the exact bars posted)
    loop.json     (generated — cache key + tags, lets re-renders work without the drive)
    frame.png     (generated — still preview)
    reel.mp4      (generated)
    caption.txt   (generated)
```

`post.yaml`:

```yaml
audio: /Volumes/Techno/Bandcamp/Surgeon - Floorshow.flac
start: "1:32.400"      # downbeat of bar 1 — m:ss.mmm, h:mm:ss.mmm or seconds
bpm: 139.5
photo_tag: berlinphoto # optional, shown first
tags: [techno, vinyl]
label: Dynamic Tension # optional
# artist / title / album / year: optional overrides of the file tags
# motion: drift        # optional per-post override
```

## Traktor integration (v2)

- `collection.nml` (NML v20). Per `ENTRY`: `LOCATION DIR/FILE/VOLUME`, `CUE_V2 TYPE="4"` = beatgrid
  anchor with `<GRID BPM>`, `CUE_V2 TYPE="0" HOTCUE="n"` = hot cue (0-based: hot cue 4 → `HOTCUE="3"`),
  `START` in ms with µs precision.
- Track lookup by file name (+ size if names clash) — Traktor's `/:`-style paths with volume
  names are awkward to map.
- No hot cue 4 on the track → clear error, unless `start:` is given in `post.yaml`.
- Library is mostly Beatport AIFF on the LaCie; ffprobe reads AIFF ID3 tags. Traktor's
  artist/title (`ENTRY ARTIST/TITLE`) are a fallback if file tags are thin.
- Risk to verify: for MP3, Traktor and ffmpeg may disagree on time zero by ~25 ms
  (encoder delay). AIFF/WAV/FLAC are unaffected.

## Pending (user, in Traktor)

1. Add the LaCie music folder(s) under Preferences → File Management → Music Folders.
2. Track Collection → *Import Music Folders*, let Traktor analyse.
3. Per track to post: check the grid, set hot cue 4 on the downbeat.

## External drive handling

If the audio path is missing: reuse `loop.wav` when `loop.json` matches the current
`audio` / `start` / `bpm`; otherwise fail with "not found — is the drive connected?".

## Out of scope (v1)

Uploading/scheduling, beat detection, beat-pulse motion, AI captions, HEIC input.

## Next

1. Render a real track in `drift` and `progress` (`--compare`), view on phone, pick default.
2. Tune safe-zone margins after checking a real upload.
