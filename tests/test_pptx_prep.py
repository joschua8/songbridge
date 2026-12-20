"""Kurze Tests für die PowerPoint-Vorbereitung: Farbauflösung, Zuschnitt/Verlauf, Schriftzuordnung, Gesamtablauf."""

from __future__ import annotations

import zipfile

import pytest
from lxml import etree
from PIL import Image

from songbridge import fonts
from songbridge.pptx_prep.colors import ColorContext, rgb_to_hex
from songbridge.pptx_prep.ooxml import NS
from songbridge.pptx_prep.render import Fill, crop_and_stretch, gradient_image

A = NS["a"]


def el(xml: str):
    return etree.fromstring(f'<root xmlns:a="{A}">{xml}</root>')[0]


OFFICE = ColorContext(theme={"dk1": "000000", "lt1": "FFFFFF", "dk2": "44546A", "lt2": "E7E6E6",
                             "accent1": "4472C4"})


# ----------------------------------------------------------------------------- Farben

def test_scheme_bg1_maps_to_lt1_via_clrmap():
    c = OFFICE.resolve(el('<a:schemeClr val="bg1"/>'))
    assert rgb_to_hex(c) == "FFFFFF" and c[3] == 1


def test_clrmap_override_swaps_bg_and_text():
    ctx = ColorContext(theme=OFFICE.theme, clr_map={**OFFICE.clr_map, "bg1": "dk1", "tx1": "lt1"})
    assert rgb_to_hex(ctx.resolve(el('<a:schemeClr val="bg1"/>'))) == "000000"
    assert rgb_to_hex(ctx.resolve(el('<a:schemeClr val="tx1"/>'))) == "FFFFFF"


def test_sysclr_uses_lastclr():
    c = OFFICE.resolve(el('<a:sysClr val="window" lastClr="FAFAFA"/>'))
    assert rgb_to_hex(c) == "FAFAFA"


def test_alpha_modifier():
    c = OFFICE.resolve(el('<a:schemeClr val="bg1"><a:alpha val="38000"/></a:schemeClr>'))
    assert c[3] == pytest.approx(0.38)


def test_lummod_lumoff_like_office_lighter_60():
    # accent1 „Heller 60 %“ in Office = lumMod 40 % + lumOff 60 % -> B4C7E7
    c = OFFICE.resolve(el('<a:schemeClr val="accent1"><a:lumMod val="40000"/><a:lumOff val="60000"/></a:schemeClr>'))
    assert rgb_to_hex(c) == "B4C7E7"


def test_shade_darkens_and_tint_lightens():
    shade = OFFICE.resolve(el('<a:schemeClr val="accent1"><a:shade val="50000"/></a:schemeClr>'))
    tint = OFFICE.resolve(el('<a:schemeClr val="accent1"><a:tint val="50000"/></a:schemeClr>'))
    base = OFFICE.resolve(el('<a:schemeClr val="accent1"/>'))
    assert sum(shade[:3]) < sum(base[:3]) < sum(tint[:3])


def test_phclr_uses_placeholder_color():
    c = OFFICE.resolve(el('<a:schemeClr val="phClr"><a:alpha val="50000"/></a:schemeClr>'), ph_color=(1, 0, 0, 1))
    assert rgb_to_hex(c) == "FF0000" and c[3] == pytest.approx(0.5)


# ----------------------------------------------------------------------------- Zuschnitt und Verlauf

def _two_band_image():
    """100×200: obere Hälfte rot, untere blau."""
    im = Image.new("RGBA", (100, 200), (255, 0, 0, 255))
    im.paste((0, 0, 255, 255), (0, 100, 100, 200))
    return im


def _near(px, rgb, tol=8):
    return all(abs(a - b) <= tol for a, b in zip(px[:3], rgb))


def test_srcrect_top_crop_shows_only_lower_part():
    out = crop_and_stretch(_two_band_image(), (0, 0.5, 0, 0), (0, 0, 0, 0), 50, 50)
    assert _near(out.getpixel((25, 2)), (0, 0, 255))
    assert _near(out.getpixel((25, 47)), (0, 0, 255))


def test_srcrect_stretches_to_full_box():
    out = crop_and_stretch(_two_band_image(), (0, 0.25, 0, 0.25), (0, 0, 0, 0), 40, 40)
    assert _near(out.getpixel((20, 5)), (255, 0, 0))
    assert _near(out.getpixel((20, 35)), (0, 0, 255))
    assert out.getchannel("A").getextrema() == (255, 255)


def test_negative_srcrect_adds_transparent_margin():
    out = crop_and_stretch(_two_band_image(), (-0.5, 0, 0, 0), (0, 0, 0, 0), 150, 200)
    assert out.getpixel((10, 50))[3] == 0          # neuer Rand links
    assert _near(out.getpixel((120, 50)), (255, 0, 0))


def test_gradient_stops_sorted_and_180_degrees_runs_right_to_left():
    # Stopps wie in Folie 3 (unsortiert): 0 % transparent, 48 %/100 % deckend
    stops = sorted([(0.48, (1, 1, 1, 1)), (0.0, (1, 1, 1, 0)), (1.0, (1, 1, 1, 1))], key=lambda s: s[0])
    im = gradient_image(Fill("grad", stops=stops, angle=180), 200, 20)
    assert im.getpixel((195, 10))[3] < 20            # Position 0 liegt bei 180° rechts
    assert im.getpixel((5, 10))[3] > 240
    mirrored = im.transpose(Image.FLIP_LEFT_RIGHT)   # flipH der Form
    assert mirrored.getpixel((5, 10))[3] < 20 and mirrored.getpixel((195, 10))[3] > 240


# ----------------------------------------------------------------------------- Schriftzuordnung

def _face(family, category="sans", weight=400, italic=False):
    return {"family": family, "legacy_family": family, "style": "Regular", "full": family, "postscript": [family],
            "weight": weight, "italic": italic, "category": category, "file": ""}


@pytest.fixture
def no_user_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(fonts, "SETTINGS_FILE", tmp_path / "font_settings.json")


def test_metric_compatible_replacement_preferred(no_user_settings):
    installed = [_face("Arial"), _face("Carlito"), _face("Caladea", "serif"), _face("Liberation Sans")]
    assert fonts.best_replacement("Calibri", installed)[0] == "Carlito"
    assert fonts.best_replacement("Cambria", installed)[0] == "Caladea"


def test_arial_falls_back_to_liberation_sans(no_user_settings):
    installed = [_face("Liberation Sans"), _face("DejaVu Sans")]
    assert fonts.best_replacement("Arial", installed)[0] == "Liberation Sans"


def test_slab_and_condensed_categories(no_user_settings):
    installed = [_face("Arial"), _face("Roboto Slab", "serif"), _face("Arial Narrow")]
    assert fonts.best_replacement("Rockwell", installed)[0] == "Roboto Slab"
    assert fonts.best_replacement("Some Font Condensed", installed)[0] == "Arial Narrow"


def test_user_mapping_wins_and_accepts_candidate_lists(no_user_settings):
    installed = [_face("Arial"), _face("Verdana")]
    assert fonts.best_replacement("AkzidenzGrotesk", installed, {"AkzidenzGrotesk": ["Nope", "Verdana"]})[0] \
        == "Verdana"


def test_font_dirs_are_configurable(tmp_path):
    try:
        fonts.set_font_dirs([tmp_path])
        assert fonts.font_dirs() == [tmp_path]
        assert fonts.installed_fonts() == []
    finally:
        fonts.set_font_dirs(None)


# ----------------------------------------------------------------------------- Gesamtablauf

def test_prepare_merges_background_and_keeps_text(tmp_path):
    pptx = pytest.importorskip("pptx")
    from pptx.util import Emu, Pt

    from songbridge.pptx_prep import Options, prepare

    prs = pptx.Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    img = tmp_path / "foto.png"
    _two_band_image().convert("RGB").save(img)
    slide.shapes.add_picture(str(img), 0, 0, Emu(6096000), Emu(6858000))
    box = slide.shapes.add_textbox(Emu(6500000), Emu(500000), Emu(5000000), Emu(1500000))
    box.text_frame.text = "Bleib noch zum Kaffee"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(40)
    box.text_frame.paragraphs[0].runs[0].font.name = "GibtEsNichtSans"
    src = tmp_path / "Test.pptx"
    prs.save(src)
    before = src.read_bytes()

    rep = prepare(src, opts=Options(renderer="python"), log=lambda m: None)
    assert src.read_bytes() == before                     # Original unverändert
    out = tmp_path / "Test_propresenter.pptx"
    assert out.exists()
    with zipfile.ZipFile(out) as z:
        xml = z.read("ppt/slides/slide1.xml").decode("utf-8")
        assert any(n.startswith("ppt/media/propresenter_hintergrund") for n in z.namelist())
    assert "Bleib noch zum Kaffee" in xml                 # Text bleibt bearbeitbar
    assert "GibtEsNichtSans" not in xml                   # fehlende Schrift ersetzt
    assert xml.count("<p:pic>") == 1                      # nur noch das Hintergrundbild
    assert rep.slides[0].merged and any(f["name"] == "GibtEsNichtSans" for f in rep.fonts)
    assert "Schriften" in rep.text()
