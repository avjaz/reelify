from pathlib import Path

import pytest

from reelify.config import Post, Template
from reelify.render import RenderError, resolve_source
from reelify.traktor import TraktorError, find_track, location_to_path

NML = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<NML VERSION="20"><HEAD COMPANY="www.native-instruments.com" PROGRAM="Traktor"></HEAD>
<COLLECTION ENTRIES="4">
  <ENTRY TITLE="Black Day (Adam Beyer Remix)" ARTIST="Somebody">
    <LOCATION DIR="/:Beatport/:" FILE="12177542_Black_Day_Adam_Beyer_Remix.aif" VOLUME="LaCie"></LOCATION>
    <TEMPO BPM="132.000000" BPM_QUALITY="100.000000"></TEMPO>
    <CUE_V2 NAME="AutoGrid" TYPE="4" START="1836.328431" LEN="0" HOTCUE="-1"><GRID BPM="132.004000"></GRID></CUE_V2>
    <CUE_V2 NAME="n.n." TYPE="0" START="28306.916666" LEN="0" HOTCUE="0"></CUE_V2>
    <CUE_V2 NAME="n.n." TYPE="0" START="92417.250000" LEN="0" HOTCUE="3"></CUE_V2>
  </ENTRY>
  <ENTRY TITLE="No Grid" ARTIST="X">
    <LOCATION DIR="/:" FILE="nogrid.aiff" VOLUME="LaCie"></LOCATION>
    <TEMPO BPM="138.500000"></TEMPO>
  </ENTRY>
  <ENTRY TITLE="Dup A"><LOCATION DIR="/:A/:" FILE="dup.aiff" VOLUME="LaCie"></LOCATION></ENTRY>
  <ENTRY TITLE="Dup B"><LOCATION DIR="/:Users/:me/:Music/:" FILE="dup.aiff" VOLUME="Macintosh HD"></LOCATION></ENTRY>
</COLLECTION>
<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES><NODE TYPE="PLAYLIST" NAME="p"><PLAYLIST ENTRIES="1">
  <ENTRY><PRIMARYKEY TYPE="TRACK" KEY="LaCie/:Beatport/:nogrid.aiff"></PRIMARYKEY></ENTRY>
</PLAYLIST></NODE></SUBNODES></NODE></PLAYLISTS>
</NML>
"""
BLACK_DAY = Path("/Volumes/LaCie/Beatport/12177542_Black_Day_Adam_Beyer_Remix.aif")


@pytest.fixture
def nml(tmp_path: Path) -> Path:
    path = tmp_path / "collection.nml"
    path.write_text(NML)
    return path


def test_location_to_path() -> None:
    assert location_to_path("LaCie", "/:Beatport/:", "a.aif") == Path("/Volumes/LaCie/Beatport/a.aif")
    assert location_to_path("Macintosh HD", "/:Users/:me/:", "a.aif") == Path("/Users/me/a.aif")
    assert location_to_path("", "/:", "a.mp3") == Path("/a.mp3")


def test_hot_cue_4_is_stored_as_hotcue_3_in_ms(nml: Path) -> None:
    track = find_track(nml, BLACK_DAY)
    assert track.hotcues[4] == pytest.approx(92.41725)
    assert track.hotcues[1] == pytest.approx(28.306916666)


def test_grid_bpm_preferred_over_analysed_tempo(nml: Path) -> None:
    assert find_track(nml, BLACK_DAY).bpm == pytest.approx(132.004)


def test_tempo_used_when_no_grid(nml: Path) -> None:
    assert find_track(nml, Path("nogrid.aiff")).bpm == pytest.approx(138.5)


def test_match_by_file_name_resolves_path_and_tags(nml: Path) -> None:
    track = find_track(nml, Path("12177542_Black_Day_Adam_Beyer_Remix.aif"))
    assert track.path == BLACK_DAY
    assert track.tags() == {"artist": "Somebody", "title": "Black Day (Adam Beyer Remix)"}


def test_duplicate_names_resolved_by_full_path_else_ambiguous(nml: Path) -> None:
    assert find_track(nml, Path("/Volumes/LaCie/A/dup.aiff")).title == "Dup A"
    with pytest.raises(TraktorError, match="2×"):
        find_track(nml, Path("dup.aiff"))


def test_unknown_track(nml: Path) -> None:
    with pytest.raises(TraktorError, match="not in the Traktor collection"):
        find_track(nml, Path("missing.aiff"))


def _post(audio: str, **kw: object) -> Post:
    return Post(folder=Path("."), photo=Path("p.jpg"), audio=Path(audio), start=kw.get("start"),  # type: ignore[arg-type]
                bpm=kw.get("bpm"), cue=kw.get("cue", 4))  # type: ignore[arg-type]


def test_source_from_traktor(nml: Path) -> None:
    src = resolve_source(_post(str(BLACK_DAY)), Template(traktor_collection=str(nml)))
    assert (src.audio, src.start, src.bpm) == (BLACK_DAY, pytest.approx(92.41725), pytest.approx(132.004))
    assert src.origin == "hot cue 4 + Traktor grid BPM"


def test_post_yaml_values_win_over_traktor(nml: Path) -> None:
    src = resolve_source(_post(str(BLACK_DAY), start=10.0, bpm=130.0), Template(traktor_collection=str(nml)))
    assert (src.start, src.bpm, src.origin) == (10.0, 130.0, "post.yaml")


def test_missing_hot_cue_is_a_clear_error(nml: Path) -> None:
    with pytest.raises(RenderError, match="no hot cue 4 on nogrid.aiff"):
        resolve_source(_post("nogrid.aiff"), Template(traktor_collection=str(nml)))
