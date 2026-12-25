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


# ----------------------------------------------------------------------------- Umbrüche und Schriften wie im Original

def _prepared(tmp_path, build, **opts):
    from songbridge.pptx_prep import Options, prepare
    src = _deck(tmp_path, build)
    rep = prepare(src, opts=Options(renderer="python", **opts), log=lambda m: None)
    return rep, tmp_path / "Deck_propresenter.pptx"


def _text_shapes(path, n=1):
    return {"".join(sp.itertext()).strip(): sp for sp in _slide_xml(path, n).iter(f"{{{_P}}}sp")}


def _lines(sp, safety=1.0):
    """Zeilenzahl des fertigen Felds, gemessen mit der eingesetzten Schrift."""
    from songbridge.pptx_prep import fit
    from songbridge.pptx_prep.ooxml import find, int_attr
    paras = fit._cell_paras(find(sp, "p:txBody"), {})
    ext = find(sp, "p:spPr/a:xfrm/a:ext")
    return fit.measure(paras, int_attr(ext, "cx"), int_attr(ext, "cy"), find(sp, "p:txBody/a:bodyPr"),
                       width_safety=safety)


def _snug_box(shapes, text, y, size=40, face=None, x=1000000):
    """Feld genau so breit wie der Text, ohne Innenabstand (so exportieren Canva & Co.)."""
    from pptx.util import Emu, Pt

    from songbridge.pptx_prep import fit
    font = face or fonts.best_replacement("Arial")[0]
    width = fit.text_width(text, font, size)
    box = shapes.add_textbox(Emu(x), Emu(y), Emu(round(width * 12700 * 1.01)), Emu(size * 12700 * 5 // 4))
    tf = box.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.word_wrap = True
    tf.text = text
    tf.paragraphs[0].runs[0].font.size = Pt(size)
    tf.paragraphs[0].runs[0].font.name = font
    return box


@pytest.fixture
def some_font():
    if not fonts.installed_families():
        pytest.skip("keine Schriften installiert")
    return fonts.best_replacement("Arial")[0]


def test_snug_line_does_not_wrap(tmp_path, some_font):
    _rep, out = _prepared(tmp_path, lambda prs: _snug_box(
        prs.slides.add_slide(prs.slide_layouts[6]).shapes, "Für alle da", 1000000))
    assert _lines(_text_shapes(out)["Für alle da"], safety=0.96).lines == 1


def test_text_in_groups_is_fitted_and_group_dissolved(tmp_path, some_font):
    from pptx.util import Emu

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        grp = s.shapes.add_group_shape()
        grp.shapes.add_shape(1, Emu(900000), Emu(900000), Emu(5000000), Emu(900000))
        inner = grp.shapes.add_group_shape()
        _snug_box(inner.shapes, "Anna Beispiel", 1000000)
        _snug_box(s.shapes, "Danach", 4000000)

    rep, out = _prepared(tmp_path, build)
    sld = _slide_xml(out, 1)
    assert not list(sld.iter(f"{{{_P}}}grpSp"))
    shapes = _text_shapes(out)
    assert _lines(shapes["Anna Beispiel"], safety=0.96).lines == 1
    assert rep.slides[0].bg_image                      # die Grafik der Gruppe liegt im Hintergrundbild
    off = shapes["Anna Beispiel"].find(".//a:off", NS)
    assert abs(int(off.get("x")) - 1000000) < 20000 and abs(int(off.get("y")) - 1000000) < 150000


def test_group_scale_and_rotation_are_applied():
    from songbridge.pptx_prep.groups import flatten_text_groups
    p = NS["p"]
    tree = etree.fromstring(
        f'<p:spTree xmlns:p="{p}" xmlns:a="{A}"><p:grpSp><p:nvGrpSpPr><p:cNvPr id="7" name="G"/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm rot="5400000"><a:off x="1000" y="1000"/><a:ext cx="4000" cy="2000"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="2000" cy="1000"/></a:xfrm></p:grpSpPr>'
        '<p:sp><p:nvSpPr><p:cNvPr id="8" name="T"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/>'
        '<a:ext cx="1000" cy="1000"/></a:xfrm></p:spPr><p:txBody><a:bodyPr/><a:p><a:r><a:t>Hallo</a:t></a:r></a:p>'
        '</p:txBody></p:sp></p:grpSp></p:spTree>')
    assert flatten_text_groups(tree) == {"7"}
    xf = tree.find("p:sp/p:spPr/a:xfrm", NS)
    off, ext = xf.find("a:off", NS), xf.find("a:ext", NS)
    assert xf.get("rot") == "5400000"
    assert (ext.get("cx"), ext.get("cy")) == ("2000", "2000")
    # linke Hälfte der Gruppe, um 90° im Uhrzeigersinn gedreht -> obere Hälfte
    assert (off.get("x"), off.get("y")) == ("2000", "0")


def _embed_font(path, name, data):
    """Schrift unkomprimiert in die Präsentation einbetten, wie es Canva macht."""
    from songbridge.pptx_prep.ooxml import Package
    pkg = Package.load(path)
    pkg.add_part("ppt/fonts/font1.fntdata", data)
    pkg.ensure_default_content_type("fntdata", "application/x-fontdata")
    rid = pkg.add_rel(pkg.presentation, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font",
                      "ppt/fonts/font1.fntdata")
    r = NS["r"]
    pkg.xml(pkg.presentation).append(etree.fromstring(
        f'<p:embeddedFontLst xmlns:p="{_P}" xmlns:r="{r}"><p:embeddedFont><p:font typeface="{name}"/>'
        f'<p:regular r:id="{rid}"/></p:embeddedFont></p:embeddedFontLst>'))
    pkg.save(path)


def test_embedded_font_tells_original_width(tmp_path, some_font):
    """Fehlt die Schrift, ist sie aber eingebettet, zählen ihre Maße: gleiche Breite gewinnt als Ersatz."""
    from pathlib import Path

    from songbridge.pptx_prep import fit
    from songbridge.pptx_prep.embedded import EmbeddedFonts, sfnt_bytes
    from songbridge.pptx_prep.ooxml import Package

    file, index = fonts.font_file(some_font)
    data = Path(file).read_bytes()
    if index or sfnt_bytes(data) is None:
        pytest.skip("Schriftsammlung lässt sich nicht einbetten")
    src = _deck(tmp_path, lambda prs: prs.slides.add_slide(prs.slide_layouts[6]))
    _embed_font(src, "Geheimschrift", data)
    emb = EmbeddedFonts(Package.load(src))
    want = fit.text_width("Gnade sei mit euch", some_font, 30)
    assert emb.width("Gnade sei mit euch", "Geheimschrift", 30) == pytest.approx(want, rel=0.02)
    assert emb.width("x", "Andere", 30) is None
    assert emb.similar([("Gnade sei mit euch", "Geheimschrift", False, False)], [some_font], fit.text_width) == some_font


def _renamed_font(some_font, chars=None, fs_type=0):
    """Installierte Schrift als „Geheimschrift“ neu verpackt; chars: nur diese Zeichen behalten."""
    import struct
    from pathlib import Path

    file, index = fonts.font_file(some_font)
    data = Path(file).read_bytes()
    if index or data[:4] == b"ttcf":
        pytest.skip("Schriftsammlung lässt sich nicht umverpacken")
    tables = {tag: data[off:off + ln] for tag, (off, ln) in fonts._read_tables(open(file, "rb"), 0).items()}
    text = {1: "Geheimschrift", 2: "Regular", 4: "Geheimschrift Regular", 6: "Geheimschrift-Regular"}
    recs, store = b"", b""
    for nid, value in text.items():
        raw = value.encode("utf-16-be")
        recs += struct.pack(">HHHHHH", 3, 1, 0x409, nid, len(raw), len(store))
        store += raw
    tables["name"] = struct.pack(">HHH", 0, len(text), 6 + len(recs)) + recs + store
    tables["OS/2"] = tables["OS/2"][:8] + struct.pack(">H", fs_type) + tables["OS/2"][10:]
    if chars is not None:
        groups = b"".join(struct.pack(">III", ord(c), ord(c), 5) for c in sorted(chars))
        tables["cmap"] = (struct.pack(">HHHHI", 0, 1, 3, 10, 12)
                          + struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, len(chars)) + groups)
    pos, head, body = 12 + 16 * len(tables), b"", b""
    for tag, raw in sorted(tables.items()):
        head += struct.pack(">4sIII", tag.encode(), 0, pos + len(body), len(raw))
        body += raw + b"\0" * (-len(raw) % 4)
    return data[:4] + struct.pack(">HHHH", len(tables), 0, 0, 0) + head + body


def test_only_complete_and_permitted_fonts_are_installable(some_font):
    assert fonts.installable(_renamed_font(some_font))["family"] == "Geheimschrift"
    assert fonts.installable(_renamed_font(some_font, chars="Gnade")) is None          # nur benutzte Zeichen eingebettet
    assert fonts.installable(_renamed_font(some_font, fs_type=2)) is None              # Lizenz verbietet es
    assert fonts.installable(b"kaputt") is None


def test_embedded_font_is_installed_on_request(tmp_path, some_font, monkeypatch):
    import json
    from urllib.parse import unquote

    pytest.importorskip("flask")
    from songbridge import app as app_mod

    folder = tmp_path / "Schriften"
    data = _renamed_font(some_font)
    old_dirs = fonts.font_dirs()
    monkeypatch.setattr(fonts, "user_font_dir", lambda: folder)
    monkeypatch.setattr(fonts, "font_dirs", lambda: [*old_dirs, folder])
    monkeypatch.setattr(fonts, "_register_windows", lambda *a: None)

    def build(prs):
        box = _snug_box(prs.slides.add_slide(prs.slide_layouts[6]).shapes, "Herzlich willkommen", 1000000)
        box.text_frame.paragraphs[0].runs[0].font.name = "Geheimschrift"

    src = _deck(tmp_path, build)
    _embed_font(src, "Geheimschrift", data)
    client = app_mod.app.test_client()

    def post(url, **extra):
        with open(src, "rb") as fh:
            return client.post(url, data={"file": (fh, "Deck.pptx"), **extra})

    def missing():
        return json.loads(unquote(post("/api/pptx/propresenter").headers["X-Missing-Fonts"]))

    try:
        assert [(m["name"], m["installable"]) for m in missing()] == [("Geheimschrift", True)]
        assert not folder.exists()                                     # ohne Klick wird nichts installiert
        assert post("/api/fonts/install", fonts='["Andere"]').status_code == 400
        assert post("/api/fonts/install", fonts='["Geheimschrift"]').get_json() == {"installed": ["Geheimschrift"]}
        assert [p.read_bytes() for p in folder.iterdir()] == [data]
        assert missing() == []
    finally:
        monkeypatch.undo()
        fonts.installed_fonts(refresh=True)


def test_wider_replacement_keeps_lines_and_words(tmp_path, some_font, monkeypatch):
    """Ersatzschrift 50 % breiter als das Original: keine neuen Umbrüche, kein Text weit über das Feld hinaus."""
    from songbridge.pptx_prep import embedded, fit

    monkeypatch.setattr(embedded.EmbeddedFonts, "width", lambda self, text, face, size, bold=False, italic=False: (
        fit.text_width(text, some_font, size, bold, italic) / 1.5 if face == "Schmalschrift" else None))
    monkeypatch.setattr(embedded.EmbeddedFonts, "similar", lambda self, *a: None)
    old_width = {}

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        for i, text in enumerate(("GEMEINDEFREIZEIT", "Herbst an der Nordsee")):
            box = _snug_box(s.shapes, text, 1000000 + i * 2000000, face=some_font)
            box.width = round(box.width / 1.5)
            box.text_frame.paragraphs[0].runs[0].font.name = "Schmalschrift"
            old_width[text] = box.width

    rep, out = _prepared(tmp_path, build, font_map={"Schmalschrift": some_font})
    for text, sp in _text_shapes(out).items():
        got = _lines(sp)
        assert got.lines == 1 and not got.overflow_word, text
        assert got.max_line * 12700 <= old_width[text] * 1.06, text
    assert [(m["name"], m["replacement"], m["slides"]) for m in rep.missing] == [("Schmalschrift", some_font, [1])]


def test_exact_line_spacing_shrinks_with_text(tmp_path, some_font):
    from pptx.util import Emu, Pt

    def build(prs):
        box = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(
            Emu(500000), Emu(500000), Emu(8000000), Emu(6000000))
        box.text_frame.word_wrap = True
        box.text_frame.text = "\n".join(["Zeile"] * 12)
        for p in box.text_frame.paragraphs:
            p.line_spacing = Pt(60)
            p.runs[0].font.size, p.runs[0].font.name = Pt(50), some_font

    rep, out = _prepared(tmp_path, build)
    (_name, scale, ok), = rep.slides[0].shrunk
    spacing = int(_slide_xml(out, 1).find(".//a:lnSpc/a:spcPts", NS).get("val")) / 100
    assert ok and spacing == pytest.approx(60 * scale, abs=0.6)


def test_trailing_empty_lines_do_not_shrink_text(tmp_path, some_font):
    from pptx.util import Emu, Pt

    def build(prs):
        box = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(
            Emu(500000), Emu(3000000), Emu(8000000), Emu(1200000))
        box.text_frame.text = "Termine" + "\n" * 10
        for p in box.text_frame.paragraphs:
            p.font.size = Pt(40)

    rep, _out = _prepared(tmp_path, build)
    assert not rep.slides[0].shrunk


def test_caption_keeps_its_place(tmp_path, some_font, monkeypatch):
    """Beschriftung unter einem Bild rutscht nicht nach oben: weder am Folienrand noch wenn sie kleiner wird."""
    from pptx.util import Pt

    from songbridge.pptx_prep import embedded, fit
    monkeypatch.setattr(embedded.EmbeddedFonts, "width", lambda self, text, face, size, bold=False, italic=False: (
        fit.text_width(text, some_font, size, bold, italic) / 1.5 if face == "Schmalschrift" else None))
    monkeypatch.setattr(embedded.EmbeddedFonts, "similar", lambda self, *a: None)
    edge, narrow = 6858000 - 40 * 12700, 3000000

    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        for text, y, face in (("Am Rand", edge, some_font), ("Unter dem Bild", narrow, "Schmalschrift")):
            box = _snug_box(s.shapes, text, y)
            p = box.text_frame.paragraphs[0]
            p.line_spacing, p.runs[0].font.name = Pt(48), face
            if face != some_font:
                box.width = round(box.width / 1.5)

    rep, out = _prepared(tmp_path, build, font_map={"Schmalschrift": some_font})
    assert [ok for _n, _s, ok in rep.slides[0].shrunk] == [True]            # nur die mit der breiteren Ersatzschrift
    shapes = _text_shapes(out)

    def baseline(sp):
        """Wie ProPresenter sie setzt: 0,95 × Schriftgröße unter der Feldoberkante."""
        return int(sp.find(".//a:off", NS).get("y")) + 0.95 * int(sp.find(".//a:rPr", NS).get("sz")) * 127

    want = (48 - 0.2 * 40) * 12700                            # im Original: Zeilenabstand 48, Schrift 40
    assert baseline(shapes["Unter dem Bild"]) == pytest.approx(narrow + want, abs=12700)
    assert baseline(shapes["Am Rand"]) == pytest.approx(6858000 - 0.03 * 40 * 12700, abs=12700)   # nicht darunter


def test_missing_weight_uses_an_installed_face(monkeypatch):
    """Nur der fette Schnitt ist da: ProPresenter würde „… Medium“ als fehlend melden."""
    def rec(family, weight, full):
        return {"family": family, "legacy_family": family, "style": "", "full": full, "postscript": [], "weight": weight,
                "italic": False, "category": "sans", "file": ""}

    recs = [rec("Schmal", 700, "Schmal Bold")]
    monkeypatch.setattr(fonts, "installed_fonts", lambda refresh=False: recs)
    monkeypatch.setattr(fonts, "_index", {"schmal": {"Schmal"}, "schmalbold": {"Schmal"}})
    monkeypatch.setattr(fonts, "_fam_index", {"schmal": recs})
    assert fonts.exact_face("Schmal Medium", bold=True) == "Schmal Bold"
    assert fonts.exact_face("Schmal Bold", bold=True) == "Schmal Bold"
    assert fonts.exact_face("Schmal", bold=True) == "Schmal"
    assert fonts.exact_face("Andere") is None


def test_notes_beside_the_slide_stay_there(tmp_path, some_font):
    _rep, out = _prepared(tmp_path, lambda prs: _snug_box(
        prs.slides.add_slide(prs.slide_layouts[6]).shapes, "Notiz", 1000000, x=12500000))
    assert int(_text_shapes(out)["Notiz"].find(".//a:off", NS).get("x")) == 12500000


def test_missing_font_is_first_in_report_and_sent_to_ui(tmp_path, some_font, monkeypatch):
    import json
    from urllib.parse import unquote

    pytest.importorskip("flask")
    from songbridge import app as app_mod
    from songbridge.pptx_prep.report import short_lines

    def build(prs):
        for name in ("Gibt Es Nicht", "GibtEsNicht"):
            box = _snug_box(prs.slides.add_slide(prs.slide_layouts[6]).shapes, "Herzlich willkommen", 1000000)
            box.text_frame.paragraphs[0].runs[0].font.name = name

    rep, _out = _prepared(tmp_path, build)
    first, hint = short_lines(rep)[:2]
    assert first.startswith("Schrift „Gibt Es Nicht“ fehlt") and "Folien 1–2" in first
    assert "ProPresenter meldet" in hint
    with open(tmp_path / "Deck.pptx", "rb") as fh:
        resp = app_mod.app.test_client().post("/api/pptx/propresenter", data={"file": (fh, "Deck.pptx")})
    assert resp.status_code == 200
    sent = json.loads(unquote(resp.headers["X-Missing-Fonts"]))
    assert [(m["name"], m["slides"]) for m in sent] == [("Gibt Es Nicht", [1, 2])]
    log: list = []
    app_mod._prepare_pptx(tmp_path / "Deck.pptx", log)
    assert log[0][1][0]["from"] == "Gibt Es Nicht" and log[0][1][0]["slides"] == 2


# ----------------------------------------------------------------------------- Bilder, die früher fehlten oder falsch waren

def _emf(im):
    """EMF, die nur ein formatfüllendes Bitmap enthält (so speichert Office die Vorschau eines eingebetteten PDFs)."""
    import io
    import struct
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "BMP")
    bmp = buf.getvalue()
    start = struct.unpack_from("<I", bmp, 10)[0]
    bmi, bits = bmp[14:start], bmp[start:]
    w, h = im.size
    dib = struct.pack("<4i6i4I2I2i", 0, 0, w - 1, h - 1, 0, 0, 0, 0, w, h, 80, len(bmi), 80 + len(bmi), len(bits),
                      0, 0xCC0020, w, h) + bmi + bits
    dib += b"\0" * (-len(dib) % 4)
    head = struct.pack("<4i4i4sIIIHHIIIiiii", 0, 0, w - 1, h - 1, 0, 0, 1000, 1000, b" EMF", 0x10000, 0, 3, 1, 0, 0, 0, 0,
                       w, h, 100, 100)
    return (struct.pack("<II", 1, 8 + len(head)) + head + struct.pack("<II", 81, 8 + len(dib)) + dib
            + struct.pack("<IIIII", 14, 20, 0, 16, 20))


def _ole_frame(pic_rid):
    r = NS["r"]
    return etree.fromstring(
        f'<p:graphicFrame xmlns:p="{_P}" xmlns:a="{A}" xmlns:r="{r}"><p:nvGraphicFramePr><p:cNvPr id="2" name="Objekt 1"/>'
        '<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="12192000" '
        'cy="6858000"/></p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/presentationml/2006/ole">'
        '<p:oleObj name="PDF" progId="Acrobat.Document.DC"><p:embed/><p:pic><p:nvPicPr><p:cNvPr id="0" name=""/>'
        f'<p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{pic_rid}"/><a:stretch><a:fillRect/></a:stretch>'
        '</p:blipFill><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="12192000" cy="6858000"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic></p:oleObj></a:graphicData></a:graphic>'
        '</p:graphicFrame>')


@pytest.mark.parametrize("vector", [False, True])
def test_embedded_pdf_page_does_not_vanish(tmp_path, vector):
    """Folie, die nur aus einem eingebetteten PDF besteht: Vorschau kommt ins Bild, sonst bleibt das Objekt stehen."""
    from songbridge.pptx_prep import Options, prepare
    from songbridge.pptx_prep.ooxml import REL_IMAGE, Package

    src = _deck(tmp_path, lambda prs: prs.slides.add_slide(prs.slide_layouts[6]))
    pkg = Package.load(src)
    part = pkg.slides()[0]
    data = _emf(Image.new("RGB", (64, 36), (200, 30, 30)))
    if vector:
        import struct
        data = data[:-20] + struct.pack("<IIii", 54, 16, 5, 5) + data[-20:]       # EMR_LINETO: echte Vektorgrafik
    pkg.add_part("ppt/media/vorschau.emf", data)
    pkg.ensure_default_content_type("emf", "image/x-emf")
    pkg.xml(part).find("p:cSld/p:spTree", NS).append(_ole_frame(pkg.add_rel(part, REL_IMAGE, "ppt/media/vorschau.emf")))
    pkg.save(src)
    rep = prepare(src, opts=Options(renderer="python", image_format="png"), log=lambda m: None)
    out = Package.load(tmp_path / "Deck_propresenter.pptx")
    kept = list(out.xml(out.slides()[0]).iter(f"{{{_P}}}graphicFrame"))
    if vector:
        assert kept and any("Objekt 1" in w for w in rep.slides[0].warnings)
    else:
        import io
        name = next(n for n in out.parts if "propresenter_hintergrund" in n)
        assert not kept
        assert _near(Image.open(io.BytesIO(out.parts[name])).convert("RGB").getpixel((900, 500)), (200, 30, 30))


def _render_shape(tmp_path, build):
    from songbridge.pptx_prep.ooxml import Package, SlideChain
    from songbridge.pptx_prep.render import Renderer
    pkg = Package.load(_deck(tmp_path, build))
    return Renderer(pkg, SlideChain.of(pkg, pkg.slides()[0]), 1280, 720).render().convert("RGB")


def test_inner_contour_of_free_form_is_a_hole(tmp_path):
    from pptx.dml.color import RGBColor
    from pptx.util import Emu

    def build(prs):
        fb = prs.slides.add_slide(prs.slide_layouts[6]).shapes.build_freeform(Emu(1000000), Emu(1000000))
        fb.add_line_segments([(Emu(5000000), Emu(1000000)), (Emu(5000000), Emu(5000000)), (Emu(1000000), Emu(5000000))])
        fb.move_to(Emu(2000000), Emu(2000000))
        fb.add_line_segments([(Emu(4000000), Emu(2000000)), (Emu(4000000), Emu(4000000)), (Emu(2000000), Emu(4000000))])
        shape = fb.convert_to_shape()
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(0, 0, 0)

    im = _render_shape(tmp_path, build)
    assert _near(im.getpixel((157, 315)), (0, 0, 0))          # Rand gefüllt
    assert _near(im.getpixel((315, 315)), (255, 255, 255))    # Mitte offen


def test_photo_rotation_is_not_applied_twice(tmp_path):
    """Handyfotos: PowerPoint dreht die Form (rot), die EXIF-Drehung im Bild darf nicht noch dazukommen."""
    import io

    from pptx.util import Emu

    im = Image.new("RGB", (400, 300), (0, 0, 255))
    im.paste((255, 0, 0), (0, 0, 200, 300))                   # gespeicherte Pixel: links rot
    exif = Image.Exif()
    exif[274] = 6
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif, quality=95)

    def build(prs):
        buf.seek(0)
        pic = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_picture(
            buf, Emu(4000000), Emu(2000000), Emu(4000000), Emu(3000000))
        pic.rotation = 90

    got = _render_shape(tmp_path, build)
    cx, cy = round(6000000 / 9525), round(3500000 / 9525)
    assert _near(got.getpixel((cx, cy - 150)), (255, 0, 0), 20)     # links wird durch die Drehung oben
    assert _near(got.getpixel((cx, cy + 150)), (0, 0, 255), 20)


def test_svg_fill_without_png_is_drawn(tmp_path):
    """PowerPoint für Mac speichert SVG-Formfüllungen (Canva) ohne PNG daneben: trotzdem ins Hintergrundbild."""
    import io

    from PIL import Image

    from songbridge.pptx_prep import Options, prepare
    from songbridge.pptx_prep.ooxml import REL_IMAGE, SVG_NS, Package

    src = _deck(tmp_path, lambda prs: prs.slides.add_slide(prs.slide_layouts[6]))
    pkg = Package.load(src)
    slide = pkg.slides()[0]
    pkg.add_part("ppt/media/image1.svg", b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 10">'
                                         b'<rect width="10" height="10" fill="#ff0000"/></svg>')
    pkg.ensure_default_content_type("svg", "image/svg+xml")
    rid = pkg.add_rel(slide, REL_IMAGE, "ppt/media/image1.svg")
    pkg.xml(slide).find(".//p:spTree", NS).append(etree.fromstring(
        f'<p:sp xmlns:p="{_P}" xmlns:a="{NS["a"]}" xmlns:r="{NS["r"]}"><p:nvSpPr><p:cNvPr id="9" name="Freeform 9"/>'
        f'<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="12192000" cy="6858000"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:blipFill><a:blip><a:extLst>'
        f'<a:ext uri="{{96DAC541-7B7A-43D3-8B79-37D633B846F1}}"><v:svgBlip xmlns:v="{SVG_NS}" r:embed="{rid}"/></a:ext>'
        f'</a:extLst></a:blip><a:stretch><a:fillRect/></a:stretch></a:blipFill></p:spPr></p:sp>'))
    pkg.save(src)
    prepare(src, opts=Options(renderer="python"), log=lambda m: None)
    out = Package.load(tmp_path / "Deck_propresenter.pptx")
    assert "Freeform 9" not in etree.tostring(out.xml(out.slides()[0])).decode()
    im = Image.open(io.BytesIO(next(v for k, v in out.parts.items() if "hintergrund" in k))).convert("RGB")
    left, right = (im.getpixel((round(im.width * f), im.height // 2)) for f in (0.25, 0.75))
    assert left[0] > 240 and left[1] < 20 and min(right) > 240


def test_missing_svg_package_is_reported(monkeypatch):
    """Ohne resvg-py nicht still eine Datei bauen, in der Grafiken fehlen."""
    import sys

    from songbridge.pptx_prep.render import svg_bitmap
    monkeypatch.setitem(sys.modules, "resvg_py", None)
    with pytest.raises(RuntimeError, match="requirements.txt"):
        svg_bitmap(b"<svg/>", (10, 10))


def test_renamed_font_is_a_valid_file(some_font):
    """Prüfsummen müssen stimmen, sonst weisen Windows und macOS die Schrift ab."""
    import io
    import struct
    from pathlib import Path

    from PIL import ImageFont

    data = fonts.renamed(Path(fonts.font_file(some_font)[0]).read_bytes(), "Geheimschrift Fett", "bold")
    names = fonts._names(fonts._table(data, "name"))
    assert (names[1], names[2], names[4]) == ("Geheimschrift Fett", "Bold", "Geheimschrift Fett Bold")
    assert sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF == 0xB1B0AFBA
    assert ImageFont.truetype(io.BytesIO(data), 20).getlength("Amen") > 0


def test_before_image_uses_the_embedded_font(tmp_path, some_font):
    """„Vorher“ ist das Original: Die eingebettete Schrift gilt im Bild, auch wenn sie hier nicht installiert ist."""
    from pathlib import Path

    from PIL import ImageChops, ImageStat

    from songbridge.pptx_prep import backends, check
    if not backends.find_soffice():
        pytest.skip("braucht LibreOffice")
    # Schrift mit unverwechselbar breiten Zeichen: Festbreite statt des üblichen Ersatzes
    mono = next((f for f in ("DejaVu Sans Mono", "Liberation Mono", "Courier New") if fonts.is_installed(f)), None)
    if not mono or fonts.font_file(mono)[1]:
        pytest.skip("keine Festbreitenschrift als einzelne Datei")

    def deck(name, typeface):
        (tmp_path / name).mkdir()

        def build(prs):
            box = _snug_box(prs.slides.add_slide(prs.slide_layouts[6]).shapes, "Willkommen iiii", 1000000)
            box.text_frame.paragraphs[0].runs[0].font.name = typeface
        return _deck(tmp_path / name, build)

    secret, plain, without = deck("a", "Geheimschrift"), deck("b", mono), deck("c", "Geheimschrift")
    _embed_font(secret, "Geheimschrift", Path(fonts.font_file(mono)[0]).read_bytes())
    shown, want, wrong = (check.render(p, "libreoffice", 640)[1] for p in (secret, plain, without))

    def off(a, b):
        return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean)
    assert off(shown, want) < off(wrong, want) / 5


def test_fonts_missing_in_the_before_image_are_named(tmp_path, some_font):
    from pathlib import Path

    from songbridge.pptx_prep import Options, check, prepare

    def build(prs):
        shapes = prs.slides.add_slide(prs.slide_layouts[6]).shapes
        for y, name in ((1000000, "Geheimschrift"), (3000000, "Unbekannt")):
            _snug_box(shapes, "Willkommen", y).text_frame.paragraphs[0].runs[0].font.name = name
    src = _deck(tmp_path, build)
    _embed_font(src, "Geheimschrift", Path(fonts.font_file(some_font)[0]).read_bytes())
    rep = prepare(src, tmp_path / "x.pptx", Options(renderer="python"), log=lambda m: None)
    assert check.fonts_missing_before(src, rep, "libreoffice") == ["Unbekannt"]
