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


# ----------------------------------------------------------------------------- Einpassen und Animationen

_P = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _click_timing(spids):
    """Hauptsequenz: je Klick ein Eingangseffekt auf die Form spid."""
    clicks, n = "", 2
    for spid in spids:
        a, b, c, d = n + 1, n + 2, n + 3, n + 4
        n += 4
        clicks += (f'<p:par><p:cTn id="{a}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst>'
                   f'<p:childTnLst><p:par><p:cTn id="{b}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst>'
                   f'<p:childTnLst><p:par><p:cTn id="{c}" presetID="1" presetClass="entr" presetSubtype="0" '
                   f'fill="hold" nodeType="clickEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
                   f'<p:set><p:cBhvr><p:cTn id="{d}" dur="1" fill="hold"/><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl>'
                   f'<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
                   f'<p:to><p:strVal val="visible"/></p:to></p:set></p:childTnLst></p:cTn></p:par></p:childTnLst>'
                   f'</p:cTn></p:par></p:childTnLst></p:cTn></p:par>')
    return etree.fromstring(
        f'<p:timing xmlns:p="{_P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">'
        f'<p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq">'
        f'<p:childTnLst>{clicks}</p:childTnLst></p:cTn></p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')


def _deck(tmp_path, build):
    pptx = pytest.importorskip("pptx")
    from pptx.util import Emu

    prs = pptx.Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    build(prs)
    src = tmp_path / "Deck.pptx"
    prs.save(src)
    return src


def _slide_xml(path, n):
    from songbridge.pptx_prep.ooxml import Package
    pkg = Package.load(path)
    return pkg.xml(pkg.slides()[n - 1])


def test_click_animations_become_one_slide_per_step(tmp_path):
    from pptx.util import Emu, Pt

    from songbridge.pptx_prep import Options, prepare

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        title = s.shapes.add_textbox(Emu(500000), Emu(300000), Emu(8000000), Emu(800000))
        title.text_frame.text = "Immer da"
        star = s.shapes.add_shape(12, Emu(600000), Emu(2000000), Emu(2000000), Emu(2000000))   # Stern
        txt = s.shapes.add_textbox(Emu(5000000), Emu(2000000), Emu(5000000), Emu(800000))
        txt.text_frame.text = "Erscheint beim zweiten Klick"
        txt.text_frame.paragraphs[0].runs[0].font.size = Pt(24)
        s.notes_slide.notes_text_frame.text = "Notiz"
        s._element.append(_click_timing([star.shape_id, txt.shape_id]))
        s2 = prs.slides.add_slide(prs.slide_layouts[6])
        s2.shapes.add_textbox(Emu(500000), Emu(300000), Emu(8000000), Emu(800000)).text_frame.text = "Danach"

    src = _deck(tmp_path, build)
    rep = prepare(src, opts=Options(renderer="python"), log=lambda m: None)
    out = tmp_path / "Deck_propresenter.pptx"
    texts = []
    for n in range(1, 5):
        sld = _slide_xml(out, n)
        assert sld.find(f"{{{_P}}}timing") is None
        texts.append("".join(sld.itertext()))
    assert len(rep.slides) == 4 and rep.splits[0][:3] == (1, 1, 3)
    assert "Immer da" in texts[0] and "Erscheint" not in texts[0]
    assert "Erscheint" not in texts[1] and "Erscheint" in texts[2]
    assert "Danach" in texts[3] and rep.slides[3].label == "4 (Original 2)"
    # Stern erst ab Schritt 2 im Hintergrundbild: Schritt 1 ohne Bild (nur Text), Schritt 2 mit Bild
    assert not rep.slides[0].merged and rep.slides[1].merged
    import pptx
    assert len(pptx.Presentation(out).slides) == 4            # Datei bleibt gültig


def test_text_gets_room_and_wrap_none_is_removed(tmp_path):
    from pptx.util import Emu, Pt

    from songbridge.pptx_prep import Options, prepare
    from songbridge.pptx_prep.ooxml import find

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        tight = s.shapes.add_textbox(Emu(500000), Emu(500000), Emu(4000000), Emu(500000))
        tight.text_frame.text = "Zeile eins\nZeile zwei\nZeile drei"
        for p in tight.text_frame.paragraphs:
            p.runs[0].font.size = Pt(20)
        nowrap = s.shapes.add_textbox(Emu(500000), Emu(3000000), Emu(1000000), Emu(600000))
        nowrap.text_frame.word_wrap = False
        nowrap.text_frame.text = "Eine ziemlich lange Zeile ohne Umbruch"
        word = s.shapes.add_textbox(Emu(500000), Emu(4500000), Emu(700000), Emu(600000))
        word.text_frame.text = "Donaudampfschifffahrtsgesellschaft"

    src = _deck(tmp_path, build)
    rep = prepare(src, opts=Options(renderer="python"), log=lambda m: None)
    sld = _slide_xml(tmp_path / "Deck_propresenter.pptx", 1)
    boxes = [sp for sp in sld.iter(f"{{{_P}}}sp")]
    ext = [find(sp, "p:spPr/a:xfrm/a:ext") for sp in boxes]
    assert int(ext[0].get("cy")) > 500000                    # Feld erhöht statt Text verkleinert
    assert find(boxes[1], "p:txBody/a:bodyPr").get("wrap") == "square"
    assert int(ext[1].get("cx")) > 1000000                   # Feld so breit wie die Zeile
    assert int(ext[2].get("cx")) > 700000                    # langes Wort bricht nicht mitten durch
    assert all(ok for _n, _s, ok in rep.slides[0].shrunk)


def test_text_on_master_stays_editable_and_out_of_background(tmp_path):
    from copy import deepcopy

    from pptx.util import Emu

    from songbridge.pptx_prep import Options, prepare
    from songbridge.pptx_prep.ooxml import Package, find, q
    from songbridge.pptx_prep.process import _design_text_shapes

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        motto = s.shapes.add_textbox(Emu(9000000), Emu(500000), Emu(2500000), Emu(900000))
        motto.text_frame.text = "Er sieht uns doch!"
        master_tree = prs.slide_master.shapes._spTree
        master_tree.append(deepcopy(motto._element))     # Motto liegt auf dem Master, nicht auf der Folie
        s.shapes._spTree.remove(motto._element)
        s.shapes.add_textbox(Emu(500000), Emu(500000), Emu(5000000), Emu(900000)).text_frame.text = "Liedtext"

    src = _deck(tmp_path, build)
    rep = prepare(src, opts=Options(renderer="python"), log=lambda m: None)
    out = tmp_path / "Deck_propresenter.pptx"
    sld = _slide_xml(out, 1)
    assert "Er sieht uns doch!" in "".join(sld.itertext())        # als Text auf der Folie
    assert sld.get("showMasterSp") == "0"                         # nicht zusätzlich vom Master
    pkg = Package.load(out)
    master = "ppt/slideMasters/slideMaster1.xml"
    assert _design_text_shapes(pkg, master)                        # Master selbst bleibt unverändert
    assert rep.slides[0].number == 1


def test_service_plan_prepares_pptx_instead_of_images(tmp_path):
    pytest.importorskip("flask")
    from pptx.util import Emu

    from songbridge import app as app_mod

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.shapes.add_textbox(Emu(500000), Emu(500000), Emu(5000000), Emu(900000)).text_frame.text = "Hallo"

    src = _deck(tmp_path, build)
    log: list = []
    out = app_mod._prepare_pptx(src, log)
    assert out.name == "Deck_propresenter.pptx" and out.exists()


def test_report_is_short_and_groups_slides():
    from pathlib import Path

    from songbridge.pptx_prep.process import Report, SlideReport
    from songbridge.pptx_prep.report import _slides

    r = Report(Path("a.pptx"), Path("a_propresenter.pptx"))
    for n in range(1, 6):
        sr = SlideReport(n)
        sr.shrunk.append(("Text", 0.98, True))                     # kleine Anpassung: nicht unter „prüfen“
        if n in (2, 3, 4):
            sr.warnings.append("„Bild“ lag über dem Text „Text“ und ist jetzt im Hintergrund (der Text verdeckt es nun).")
        r.slides.append(sr)
    text = r.text()
    assert _slides([2, 3, 4, 7]) == "Folien 2–4, 7"
    assert "Folien 2–4: eine Grafik lag über dem Text" in text
    assert "98 %" not in text
    assert len(text.splitlines()) < 15
