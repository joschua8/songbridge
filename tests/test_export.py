"""Golden master of the .pro export (T06, AK-0.2, AK-0.4).

Every fixture song (tests/fixtures/sng) is exported with the default style and the style variants of
tests/tools/make_golden.py and compared byte for byte with tests/fixtures/golden/export_*. The export
is deterministic (uuid5 IDs, no timestamps, no protobuf maps), so no normalisation is applied – see the
docstring of make_golden.py. On an intended change of the export, regenerate deliberately with
`python tests/tools/make_golden.py` and give the reason in the commit message.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from tools import make_golden

from songbridge.propresenter import proto  # noqa: F401  (pb2 modules on sys.path)
from songbridge.propresenter.export import TITLE_NAME, rtf_escape
from songbridge.songs.sng import read_sng

# isort: split
import presentation_pb2  # noqa: E402

FIXTURES = make_golden.fixtures()
VARIANTS = list(make_golden.VARIANTS)
CASES = [pytest.param(sng, v, id=f"{sng.stem}-{v}") for sng in FIXTURES for v in VARIANTS]


def _golden(sng: Path, variant: str, suffix: str) -> bytes:
    path = make_golden.GOLDEN_DIR / f"{make_golden.golden_stem(sng, variant)}{suffix}"
    assert path.is_file(), f"golden file missing: {path.name} (run tests/tools/make_golden.py deliberately)"
    return path.read_bytes()


def _parse(data: bytes) -> Any:
    pres = presentation_pb2.Presentation()
    pres.ParseFromString(data)
    return pres


def _slides(pres: Any, group_name: str) -> list[Any]:
    """Base slides of one cue group, in cue order."""
    cues = {c.uuid.string: c for c in pres.cues}
    group = next(g for g in pres.cue_groups if g.group.name == group_name)
    return [cues[cid.string].actions[0].slide.presentation.base_slide for cid in group.cue_identifiers]


def _rtf(slide: Any) -> str:
    rtf: bytes = slide.elements[0].element.text.rtf_data
    return rtf.decode("latin-1")


def _lyric_slides(pres: Any) -> list[Any]:
    """Lyric slides that carry text (an instrumental section exports an empty slide with the empty RTF)."""
    return [s for g in pres.cue_groups if g.group.name not in ("Blank", TITLE_NAME)
            for s in _slides(pres, g.group.name) if "\\pard" in _rtf(s)]


# ------------------------------------------------------------------------------ golden master


def test_fixtures_and_variants_present() -> None:
    assert [p.name for p in FIXTURES] == [
        "bom.sng", "cp1252.sng", "einsprachig.sng", "manuell.sng", "umlaute.sng", "zweisprachig.sng"]
    assert VARIANTS == ["default", "bilingual", "outline", "title_not_centered"]


def test_golden_set_complete() -> None:
    """Exactly one .pro and one .json per fixture × variant – no stale export_* files."""
    expected = {f"{make_golden.golden_stem(s, v)}{suffix}" for s in FIXTURES for v in VARIANTS for suffix in (".pro", ".json")}
    actual = {p.name for p in make_golden.GOLDEN_DIR.glob(f"{make_golden.PREFIX}*")}
    assert actual == expected


@pytest.mark.parametrize(("sng", "variant"), CASES)
def test_pro_byte_identical_to_golden(sng: Path, variant: str) -> None:
    text, data = make_golden.export(sng, variant)
    assert data == _golden(sng, variant, ".pro")
    assert text.encode("utf-8") == _golden(sng, variant, ".json")


@pytest.mark.parametrize(("sng", "variant"), CASES)
def test_export_is_deterministic(sng: Path, variant: str) -> None:
    assert make_golden.export(sng, variant) == make_golden.export(sng, variant)


def test_variants_change_the_output() -> None:
    """Each variant really differs from the default (otherwise the golden file proves nothing)."""
    sng = make_golden.SNG_DIR / "zweisprachig.sng"
    outputs = {v: make_golden.export(sng, v)[1] for v in VARIANTS}
    assert len(set(outputs.values())) == len(VARIANTS)


# ------------------------------------------------------------------------------ structure


@pytest.mark.parametrize(("sng", "variant"), CASES)
def test_pro_parses_and_has_title_slide(sng: Path, variant: str) -> None:
    data = _golden(sng, variant, ".pro")
    pres = _parse(data)
    assert pres.SerializeToString() == data  # round trip: nothing unknown or lost
    song = read_sng(sng)
    assert pres.ccli.song_title == song.title
    groups = {g.group.uuid.string: g.group.name for g in pres.cue_groups}
    arrangement = [groups[gid.string] for gid in pres.arrangements[0].group_identifiers]
    assert arrangement[:2] == ["Blank", TITLE_NAME]
    assert pres.selected_arrangement.string == pres.arrangements[0].uuid.string
    title_slides = _slides(pres, TITLE_NAME)
    assert len(title_slides) == 1
    rtf = _rtf(title_slides[0])
    assert rtf_escape(song.title.strip()) in rtf
    assert "\\f0\\b\\fs260 \\cf1 " in rtf  # title_size 130 pt, bold main font, main colour
    if song.author.strip():
        assert rtf_escape(" ".join(song.author.split())) in rtf
        assert "\\f3\\fs80 \\cf1 " in rtf  # meta_size 40 pt, not bold
    assert _lyric_slides(pres)


@pytest.mark.parametrize("sng", FIXTURES, ids=lambda p: p.stem)
def test_default_rtf_font_size_colour(sng: Path) -> None:
    pres = _parse(_golden(sng, "default", ".pro"))
    song = read_sng(sng)
    for slide in _lyric_slides(pres):
        rtf = _rtf(slide)
        assert "{\\fonttbl\\f0\\fswiss\\fcharset0 Helvetica-Bold;\\f1\\fswiss\\fcharset0 Helvetica;" \
               "\\f2\\fswiss\\fcharset0 Arial-ItalicMT;\n}" in rtf
        assert "{\\colortbl;\\red255\\green255\\blue255;}" in rtf
        assert "\\f0\\b\\fs170 \\cf1 " in rtf  # main: Helvetica bold 85 pt white
        if song.lang_count == 2:
            assert "\\f2\\i\\fs140 \\cf1 " in rtf  # translation: Arial italic 70 pt, same colour
        assert "strokewidth" not in rtf
        el = slide.elements[0].element
        assert (el.bounds.origin.y, el.bounds.size.height) == (0, 1080 - 190)
        assert el.text.attributes.font.name == "Helvetica"
        assert el.text.attributes.font.size == 85


def test_bilingual_variant_rtf() -> None:
    sng = make_golden.SNG_DIR / "zweisprachig.sng"
    pres = _parse(_golden(sng, "bilingual", ".pro"))
    slides = _lyric_slides(pres)
    default_count = len(_lyric_slides(_parse(_golden(sng, "default", ".pro"))))
    assert len(slides) == 2 * default_count  # one line pair per slide instead of two
    for slide in slides:
        rtf = _rtf(slide)
        assert "\\f2\\froman\\fcharset0 Georgia-Italic;" in rtf
        assert "{\\colortbl;\\red255\\green255\\blue255;\\red255\\green215\\blue0;}" in rtf
        assert "\\f2\\i\\fs120 \\cf2 " in rtf  # Georgia italic 60 pt, gold


def test_outline_variant_rtf() -> None:
    pres = _parse(_golden(make_golden.SNG_DIR / "einsprachig.sng", "outline", ".pro"))
    for slide in _lyric_slides(pres):
        rtf = _rtf(slide)
        assert "{\\colortbl;\\red255\\green255\\blue255;\\red255\\green0\\blue0;}" in rtf
        # 4 pt of 85 pt × 100 × 20 = 94, negative = fill + stroke; stroke colour = cf2
        assert "\\f0\\b\\fs170 \\cf1 \\outl0\\strokewidth-94 \\strokec2 " in rtf
        attrs = slide.elements[0].element.text.attributes
        assert attrs.stroke_width == 4
        assert (attrs.stroke_color.red, attrs.stroke_color.green, attrs.stroke_color.blue) == (1, 0, 0)
    title_rtf = _rtf(_slides(pres, TITLE_NAME)[0])
    assert "\\strokewidth-62 \\strokec2 " in title_rtf  # 4 pt of 130 pt


@pytest.mark.parametrize(("variant", "centered"), [("default", True), ("title_not_centered", False)])
def test_title_center(variant: str, centered: bool) -> None:
    pres = _parse(_golden(make_golden.SNG_DIR / "einsprachig.sng", variant, ".pro"))
    title_el = _slides(pres, TITLE_NAME)[0].elements[0].element
    lyric_el = _lyric_slides(pres)[0].elements[0].element
    if centered:
        assert (title_el.bounds.origin.y, title_el.bounds.size.height) == (0, 1080)
        assert title_el.text.vertical_alignment == lyric_el.text.VERTICAL_ALIGNMENT_MIDDLE
    else:
        assert title_el.bounds == lyric_el.bounds
        assert title_el.text.vertical_alignment == lyric_el.text.vertical_alignment
    assert lyric_el.text.vertical_alignment == lyric_el.text.VERTICAL_ALIGNMENT_BOTTOM
