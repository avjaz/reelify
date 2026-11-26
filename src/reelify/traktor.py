"""Read beatgrid BPM and hot cues from Traktor's collection.nml."""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

GRID_TYPE = "4"
DEFAULT_LOCATIONS = (Path("~/Documents/Music/Traktor/collection.nml"),)
NI_FOLDER = Path("~/Documents/Native Instruments")


class TraktorError(LookupError):
    pass


@dataclass(frozen=True)
class TraktorTrack:
    path: Path
    artist: str | None = None
    title: str | None = None
    bpm: float | None = None  # beatgrid BPM, else analysed TEMPO
    hotcues: dict[int, float] = field(default_factory=dict)  # 1-based number as shown in Traktor -> seconds

    def tags(self) -> dict[str, str]:
        return {k: v for k, v in (("artist", self.artist), ("title", self.title)) if v}


def find_collection(override: str | None = None) -> Path:
    """Explicit path, else ~/Documents/Music/Traktor, else the newest Native Instruments/Traktor */."""
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise TraktorError(f"Traktor collection not found: {path}")
        return path
    for candidate in DEFAULT_LOCATIONS:
        if candidate.expanduser().is_file():
            return candidate.expanduser()
    installs = sorted(NI_FOLDER.expanduser().glob("Traktor */collection.nml"), key=lambda p: p.stat().st_mtime)
    if installs:
        return installs[-1]
    raise TraktorError("no Traktor collection.nml found — set `traktor_collection:` in template.yaml")


def location_to_path(volume: str, dir_: str, file: str) -> Path:
    """Traktor stores 'VOLUME="LaCie" DIR="/:Folder/:Sub/:"' — '/:' separates folders."""
    parts = [p for p in dir_.split("/:") if p]
    root = Path("/") if volume in ("", "Macintosh HD") else Path("/Volumes") / volume
    return root.joinpath(*parts, file)


def _track(entry: ET.Element) -> TraktorTrack | None:
    loc = entry.find("LOCATION")
    if loc is None or not loc.get("FILE"):
        return None
    grid_bpm = None
    hotcues: dict[int, float] = {}
    for cue in entry.findall("CUE_V2"):
        start = float(cue.get("START", "0")) / 1000
        if cue.get("TYPE") == GRID_TYPE and grid_bpm is None:
            grid = cue.find("GRID")
            if grid is not None and grid.get("BPM"):
                grid_bpm = float(grid.get("BPM", "0"))
        number = int(cue.get("HOTCUE", "-1"))
        if number >= 0:
            hotcues[number + 1] = start  # stored 0-based, shown 1-based
    tempo = entry.find("TEMPO")
    bpm = grid_bpm or (float(tempo.get("BPM", "0")) if tempo is not None else None) or None
    return TraktorTrack(
        path=location_to_path(loc.get("VOLUME", ""), loc.get("DIR", ""), loc.get("FILE", "")),
        artist=entry.get("ARTIST"),
        title=entry.get("TITLE"),
        bpm=bpm,
        hotcues=hotcues,
    )


def find_track(collection: Path, audio: Path) -> TraktorTrack:
    """Match by file name; if several entries share it, prefer the one whose full path matches."""
    matches: list[TraktorTrack] = []
    in_collection = False
    for event, elem in ET.iterparse(collection, events=("start", "end")):
        if elem.tag == "COLLECTION":
            in_collection = event == "start"
            if not in_collection:
                break
        elif event == "end" and elem.tag == "ENTRY" and in_collection:
            loc = elem.find("LOCATION")
            if loc is not None and loc.get("FILE") == audio.name:
                track = _track(elem)
                if track:
                    matches.append(track)
            elem.clear()
    if not matches:
        raise TraktorError(f"{audio.name} is not in the Traktor collection ({collection})")
    exact = [m for m in matches if m.path == audio]
    if exact or len(matches) == 1:
        return (exact or matches)[0]
    raise TraktorError(
        f"{audio.name} appears {len(matches)}× in Traktor: " + ", ".join(str(m.path) for m in matches)
    )
