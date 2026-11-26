import pytest

from reelify.metadata import MetadataError, TrackInfo, resolve

BANDCAMP_VA = {
    "ARTIST": "Surgeon",
    "album_artist": "Various Artists",
    "TITLE": "Floorshow",
    "ALBUM": "Dynamic Tension Vol. 1",
    "DATE": "1998-05-01",
}


def test_reads_tags_case_insensitively_and_prefers_track_artist() -> None:
    assert resolve(BANDCAMP_VA, {}) == TrackInfo(
        artist="Surgeon", title="Floorshow", album="Dynamic Tension Vol. 1", label=None, year="1998"
    )


def test_post_yaml_overrides_win() -> None:
    info = resolve(BANDCAMP_VA, {"artist": "Regis", "label": "Downwards", "year": 1997})
    assert (info.artist, info.title, info.label, info.year) == ("Regis", "Floorshow", "Downwards", "1997")


def test_blank_override_falls_back_to_tag() -> None:
    assert resolve(BANDCAMP_VA, {"artist": "  "}).artist == "Surgeon"


def test_album_artist_used_when_no_track_artist() -> None:
    assert resolve({"album_artist": "Rrose", "title": "Waterfall"}, {}).artist == "Rrose"


def test_label_falls_back_to_publisher_tag() -> None:
    assert resolve({**BANDCAMP_VA, "publisher": "Counterbalance"}, {}).label == "Counterbalance"


@pytest.mark.parametrize(("date", "year"), [("2019", "2019"), ("2019-03-01", "2019"), ("March 2019", "2019"), ("n/a", None)])
def test_year_extraction(date: str, year: str | None) -> None:
    assert resolve({"artist": "A", "title": "T", "date": date}, {}).year == year


def test_missing_title_fails_loudly() -> None:
    with pytest.raises(MetadataError, match="title"):
        resolve({"artist": "Surgeon"}, {})


def test_missing_everything_can_be_supplied_by_post_yaml() -> None:
    assert resolve({}, {"artist": "Surgeon", "title": "Floorshow"}).title == "Floorshow"
