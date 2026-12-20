"""Erzeugt Stolpersteine-Test.pptx (Fälle, an denen der ProPresenter-Import scheitern kann). Braucht python-pptx.

    python tests/make_stolpersteine.py /pfad/Stolpersteine-Test.pptx
"""
import sys
from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NSD = f'xmlns:a="{A}" xmlns:p="{P}" xmlns:r="{R}"'
out = sys.argv[1]
import os, tempfile
TMP = tempfile.mkdtemp(prefix="stolpersteine-")
FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/Library/Fonts/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf") if os.path.exists(f)), None)

def img(w, h, c1, c2, label, path):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c1, c2)))
    f = (ImageFont.truetype(FONT, max(20, w // 10)) if FONT else ImageFont.load_default())
    for i, lab in enumerate(label):
        d.text((w * 0.08, h * (0.08 + i * 0.3)), lab, font=f, fill="white", stroke_width=3, stroke_fill="black")
    for k in range(0, w, w // 8):
        d.line([(k, 0), (k, h)], fill=(255, 255, 255), width=2)
    im.save(path)
    return path

foto = img(1000, 1500, (200, 120, 40), (40, 60, 160), ["OBEN", "MITTE", "UNTEN", "ENDE"], TMP + "/hoch.png")
quer = img(1600, 900, (30, 140, 90), (220, 220, 60), ["LINKS", "QUER"], TMP + "/quer.png")
logo = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
ImageDraw.Draw(logo).rounded_rectangle((0, 0, 399, 119), 30, fill=(0, 120, 60, 230))
ImageDraw.Draw(logo).text((30, 30), "LOGO", fill="white",
                          font=ImageFont.truetype(FONT, 50) if FONT else ImageFont.load_default())
logo.save(TMP + "/logo.png")

prs = Presentation()
prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
SW, SH = prs.slide_width, prs.slide_height
L_TITLE, L_TITLE_CONTENT, L_BLANK, L_TITLE_ONLY = prs.slide_layouts[0], prs.slide_layouts[1], prs.slide_layouts[6], prs.slide_layouts[5]

def sppr(shape):
    return shape._element.spPr

def set_xml(parent, xml, before=None):
    el = etree.fromstring(f'<x {NSD}>{xml}</x>')[0]
    if before is not None:
        before.addprevious(el)
    else:
        parent.append(el)
    return el

def replace_fill(shape, xml):
    sp = sppr(shape)
    for c in list(sp):
        if etree.QName(c).localname in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill"):
            sp.remove(c)
    ln = sp.find(f"{{{A}}}ln")
    set_xml(sp, xml, before=ln)

def textbox(slide, x, y, w, h, text, size=24, font=None, color=None, bold=False):
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    tf = tb.text_frame; tf.word_wrap = True
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run(); r.text = line; r.font.size = Pt(size); r.font.bold = bold
        if font: r.font.name = font
        if color: r.font.color.rgb = RGBColor.from_string(color)
    return tb

def note(slide, text):
    slide.notes_slide.notes_text_frame.text = text

def anim(slide, targets):
    """targets: [(spid, is_text)] – je ein Klick, Einblenden."""
    nid = [3]
    def n():
        nid[0] += 1; return nid[0]
    clicks = ""
    for spid, _t in targets:
        a, b, c, d, e = n(), n(), n(), n(), n()
        clicks += (f'<p:par><p:cTn id="{a}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst>'
                   f'<p:par><p:cTn id="{b}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
                   f'<p:par><p:cTn id="{c}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" nodeType="clickEffect">'
                   f'<p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
                   f'<p:set><p:cBhvr><p:cTn id="{d}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
                   f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
                   f'<p:to><p:strVal val="visible"/></p:to></p:set>'
                   f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{e}" dur="500"/><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
                   f'</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>')
    bld = "".join(f'<p:bldP spid="{s}" grpId="0"/>' for s, t in targets if t)
    xml = (f'<p:timing {NSD}><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
           f'<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>{clicks}'
           f'</p:childTnLst></p:cTn><p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
           f'<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>'
           f'</p:childTnLst></p:cTn></p:par></p:tnLst>' + (f'<p:bldLst>{bld}</p:bldLst>' if bld else '') + '</p:timing>')
    sld = slide._element
    el = etree.fromstring(xml)
    ext = sld.find(f"{{{P}}}extLst")
    if ext is not None: ext.addprevious(el)
    else: sld.append(el)

def spid(shape): return shape.shape_id

# 1 ── Nachbau Folie 3: useBgFill-Rechteck, Hochformat-Foto mit srcRect, gespiegelter Verlauf mit unsortierten Stopps
s = prs.slides.add_slide(L_TITLE_CONTENT)
r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SW, SH); r._element.set("useBgFill", "1")
s.shapes._spTree.remove(r._element); s.shapes._spTree.insert(2, r._element)
pic = s.shapes.add_picture(foto, 0, 0, Emu(9669642), SH); pic.crop_top = 0.52659
g = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(5125019), 0, Emu(7066978), SH)
replace_fill(g, '<a:gradFill><a:gsLst><a:gs pos="48000"><a:schemeClr val="bg1"/></a:gs><a:gs pos="35000"><a:schemeClr val="bg1"><a:alpha val="77000"/></a:schemeClr></a:gs><a:gs pos="19000"><a:schemeClr val="bg1"><a:alpha val="38000"/></a:schemeClr></a:gs><a:gs pos="0"><a:schemeClr val="bg1"><a:alpha val="0"/></a:schemeClr></a:gs><a:gs pos="100000"><a:schemeClr val="bg1"/></a:gs></a:gsLst><a:lin ang="10800000" scaled="0"/></a:gradFill>')
sppr(g).find(f"{{{A}}}xfrm").set("flipH", "1")
set_xml(sppr(g), '<a:ln><a:noFill/></a:ln>')
for el in (r, pic, g):
    s.shapes._spTree.remove(el._element)
for i, el in enumerate((r, pic, g)):
    s.shapes._spTree.insert(2 + i, el._element)
s.shapes.title.text = "1 · Bleib noch zum Kaffee"
s.shapes.title.left, s.shapes.title.top, s.shapes.title.width, s.shapes.title.height = Emu(7531610), Emu(365125), Emu(3822189), Emu(1899912)
body = s.placeholders[1]; body.left, body.top, body.width, body.height = Emu(7531610), Emu(2434201), Emu(3822189), Emu(3742762)
body.text = "Foto: nur untere Hälfte sichtbar (UNTEN/ENDE, kein OBEN). Verlauf: links transparent, rechts weiß. Kein Blau!"
note(s, "Erwartet: Foto zeigt nur UNTEN und ENDE, weißer Verlauf nach rechts, Hintergrund weiß (nicht blau).")

# 2 ── Platzhalter erben alles vom Layout; Design-Schriften; vertauschte Farbzuordnung (dunkle Folie)
s = prs.slides.add_slide(L_TITLE_CONTENT)
s.shapes.title.text = "2 · Geerbt: Position, Größe, +mj-lt, tx1"
s.placeholders[1].text_frame.text = "Ebene 1 mit Aufzählungszeichen aus dem Master"
for lvl, t in ((1, "Ebene 2 (eingerückt)"), (2, "Ebene 3"), (0, "Wieder Ebene 1")):
    p = s.placeholders[1].text_frame.add_paragraph(); p.text = t; p.level = lvl
sld = s._element
ov = sld.find(f"{{{P}}}clrMapOvr"); [ov.remove(c) for c in list(ov)]
set_xml(ov, '<a:overrideClrMapping bg1="dk1" tx1="lt1" bg2="dk2" tx2="lt2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>')
set_xml(sld.find(f"{{{P}}}cSld"), '<p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>', before=sld.find(f"{{{P}}}cSld")[0])
note(s, "Erwartet: schwarzer Hintergrund, weißer Text (clrMapOvr), Titel in Theme-Schrift, Aufzählungen bleiben.")

# 3 ── Autofit: fontScale + lnSpcReduction, fehlende Schrift, zu viel Text
s = prs.slides.add_slide(L_TITLE_CONTENT)
s.shapes.title.text = "3 · Text bei Überlauf verkleinern"
tf = s.placeholders[1].text_frame
tf.text = "Dieser Text ist viel zu lang für das Feld und wurde von PowerPoint auf 62,5 % verkleinert."
for i in range(9):
    p = tf.add_paragraph(); p.text = f"Zeile {i + 2}: Lorem ipsum dolor sit amet, consectetur adipiscing elit."
for p in tf.paragraphs:
    for run in p.runs: run.font.name = "Gibt Es Nicht Grotesk"; run.font.size = Pt(28)
bp = s.placeholders[1]._element.find(f".//{{{A}}}bodyPr")
set_xml(bp, '<a:normAutofit fontScale="62500" lnSpcReduction="20000"/>')
note(s, "Erwartet: Schriftgröße fest ~17,5 pt, Zeilenabstand 80 %, Ersatzschrift, Text passt ins Feld.")

# 4 ── Bild ÜBER Text (Stapelwarnung), gedreht+gespiegelt, negativer Zuschnitt, Transparenz
s = prs.slides.add_slide(L_BLANK)
tb = textbox(s, 600000, 2600000, 7000000, 1500000, "4 · Dieser Text liegt UNTER einem Bild", 36, color="222222", bold=True)
p1 = s.shapes.add_picture(quer, Emu(5500000), Emu(1800000), Emu(4000000), Emu(2250000))
p1._element.spPr.find(f"{{{A}}}xfrm").set("rot", str(15 * 60000)); p1._element.spPr.find(f"{{{A}}}xfrm").set("flipV", "1")
p2 = s.shapes.add_picture(quer, Emu(300000), Emu(4300000), Emu(3600000), Emu(2200000))
src = p2._element.blipFill.find(f"{{{A}}}srcRect")
if src is None:
    src = set_xml(p2._element.blipFill, '<a:srcRect/>', before=p2._element.blipFill.find(f"{{{A}}}stretch"))
src.set("l", "-20000"); src.set("r", "-20000")
p3 = s.shapes.add_picture(quer, Emu(8000000), Emu(4500000), Emu(3600000), Emu(2000000))
set_xml(p3._element.blipFill.find(f"{{{A}}}blip"), '<a:alphaModFix amt="40000"/>')
note(s, "Erwartet: Warnung 'Bild lag über Text'. Oben rechts: Bild 15° gedreht und kopfüber. Unten links: Ränder links/rechts transparent. Unten rechts: 40 % deckend.")

# 5 ── Formen: Textfelder mit Füllung/Rahmen/Schatten, abgerundet, Ellipse, Freiform, Linie, Theme-Stil-Füllung
s = prs.slides.add_slide(L_BLANK)
b1 = textbox(s, 500000, 500000, 5000000, 1200000, "5 · Textfeld mit Füllung + Rahmen + Schatten", 24, color="FFFFFF", bold=True)
replace_fill(b1, '<a:solidFill><a:schemeClr val="accent2"><a:lumMod val="75000"/></a:schemeClr></a:solidFill>')
set_xml(sppr(b1), '<a:ln w="38100"><a:solidFill><a:srgbClr val="442D29"/></a:solidFill></a:ln>')
set_xml(sppr(b1), '<a:effectLst><a:outerShdw blurRad="76200" dist="50800" dir="2700000" algn="tl"><a:srgbClr val="000000"><a:alpha val="50000"/></a:srgbClr></a:outerShdw></a:effectLst>')
rr = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(6200000), Emu(500000), Emu(5000000), Emu(1600000))
rr.text = "Abgerundetes Rechteck mit Theme-Stil (Standardblau aus p:style!)"
el = s.shapes.add_shape(MSO_SHAPE.OVAL, Emu(800000), Emu(2400000), Emu(2500000), Emu(2500000))
replace_fill(el, '<a:gradFill><a:gsLst><a:gs pos="0"><a:srgbClr val="FFD700"/></a:gs><a:gs pos="100000"><a:srgbClr val="C00000"><a:alpha val="20000"/></a:srgbClr></a:gs></a:gsLst><a:path path="circle"><a:fillToRect l="50000" t="50000" r="50000" b="50000"/></a:path></a:gradFill>')
ff = s.shapes.build_freeform(Emu(4200000), Emu(4800000)).add_line_segments([(Emu(5400000), Emu(2600000)), (Emu(6600000), Emu(4800000)), (Emu(5400000), Emu(4200000))]).convert_to_shape()
replace_fill(ff, '<a:solidFill><a:sysClr val="windowText" lastClr="1F4E79"/></a:solidFill>')
ln = s.shapes.add_connector(1, Emu(7200000), Emu(2600000), Emu(11500000), Emu(6200000))
ln.line.width = Pt(6); ln.line.color.rgb = RGBColor(0x70, 0xAD, 0x47)
tint = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(7400000), Emu(4900000), Emu(1800000), Emu(1200000))
replace_fill(tint, '<a:solidFill><a:schemeClr val="accent1"><a:tint val="40000"/></a:schemeClr></a:solidFill>')
shade = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(9400000), Emu(4900000), Emu(1800000), Emu(1200000))
replace_fill(shade, '<a:solidFill><a:schemeClr val="accent1"><a:shade val="40000"/></a:schemeClr></a:solidFill>')
note(s, "Erwartet: Füllung/Rahmen/Schatten von Textfeldern im Hintergrundbild, Text darüber bearbeitbar. Ellipse mit rundem Verlauf, Dreieck dunkelblau (sysClr lastClr), grüne Linie, hell-/dunkelblaues Rechteck (tint/shade).")

# 6 ── Gruppen: ohne Text (-> Bild), mit Text (bleibt), verschachtelt
s = prs.slides.add_slide(L_BLANK)
textbox(s, 400000, 200000, 11000000, 800000, "6 · Gruppen", 32, bold=True)
grp = s.shapes.add_group_shape()
for i in range(4):
    sh = grp.shapes.add_shape(MSO_SHAPE.OVAL, Emu(500000 + i * 700000), Emu(1500000 + i * 300000), Emu(1200000), Emu(1200000))
    replace_fill(sh, f'<a:solidFill><a:schemeClr val="accent{i + 1}"/></a:solidFill>')
grp2 = s.shapes.add_group_shape()
bx = grp2.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(6500000), Emu(1500000), Emu(4500000), Emu(2000000))
bx.text = "Gruppe MIT Text – muss als Element erhalten bleiben"
inner = grp2.shapes.add_group_shape()
inner.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Emu(6800000), Emu(4000000), Emu(1500000), Emu(1500000))
note(s, "Erwartet: bunte Kreise im Hintergrundbild; Gruppe mit Text bleibt erhalten + Warnung im Bericht.")

# 7 ── Animationen: Text + Bild + Form einblenden (3 Klicks)
s = prs.slides.add_slide(L_TITLE_ONLY)
s.shapes.title.text = "7 · Animationen (3 Klicks)"
t1 = textbox(s, 600000, 1800000, 5000000, 1000000, "Klick 1: dieser Text erscheint", 28)
pa = s.shapes.add_picture(quer, Emu(6500000), Emu(1800000), Emu(4500000), Emu(2530000))
fo = s.shapes.add_shape(MSO_SHAPE.STAR_5_POINT, Emu(1500000), Emu(3500000), Emu(2500000), Emu(2500000))
anim(s, [(spid(t1), True), (spid(pa), False), (spid(fo), False)])
note(s, "Erwartet: Bericht meldet 3 Effekte; Bild und Stern landen im Hintergrund, deren Effekte werden entfernt, Text-Effekt bleibt. Datei muss fehlerfrei öffnen.")

# 8 ── Tabelle + Verlaufshintergrund der Folie
s = prs.slides.add_slide(L_TITLE_ONLY)
s.shapes.title.text = "8 · Tabelle auf Verlaufshintergrund"
set_xml(s._element.find(f"{{{P}}}cSld"), '<p:bg><p:bgPr><a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0"><a:srgbClr val="0B1F3A"/></a:gs><a:gs pos="100000"><a:srgbClr val="2E75B6"/></a:gs></a:gsLst><a:lin ang="5400000" scaled="1"/></a:gradFill><a:effectLst/></p:bgPr></p:bg>', before=s._element.find(f"{{{P}}}cSld")[0])
tbl = s.shapes.add_table(4, 3, Emu(1000000), Emu(2000000), Emu(10000000), Emu(3000000)).table
for rr_ in range(4):
    for cc in range(3):
        tbl.cell(rr_, cc).text = ["Tag", "Zeit", "Was"][cc] if rr_ == 0 else f"Zeile {rr_}/{cc + 1}"
note(s, "Erwartet: Verlauf dunkel→hellblau im Bild, Tabelle bleibt als bearbeitbare Tabelle.")

# 9 ── Nur Text auf einfarbigem Grund (soll unverändert bleiben)
s = prs.slides.add_slide(L_TITLE_CONTENT)
s.shapes.title.text = "9 · Nur Text, einfarbig"
s.placeholders[1].text = "Diese Folie hat keine Grafik – Hintergrund bleibt, nur Schriften werden ggf. ersetzt."
note(s, "Erwartet: Bericht 'Hintergrund unverändert'.")

# 10 ── Textfeld ragt über den Rand, überlanges Wort, wrap=none, vertikaler Text
s = prs.slides.add_slide(L_BLANK)
textbox(s, 400000, 300000, 8000000, 800000, "10 · Ränder & Umbruch", 32, bold=True)
over = textbox(s, 8500000, 1300000, 5000000, 1600000, "Dieses Feld ragt rechts über den Folienrand hinaus", 32, font="Rockwell")
lw = textbox(s, 500000, 1500000, 3000000, 1200000, "Donaudampfschifffahrtsgesellschaftskapitän", 32, font="Gibt Es Nicht Serif")
nw = textbox(s, 500000, 3200000, 3000000, 800000, "wrap=none: diese Zeile bricht nie um", 28)
nw._element.find(f".//{{{A}}}bodyPr").set("wrap", "none")
vt = textbox(s, 10000000, 3500000, 900000, 3000000, "Senkrecht", 28)
vt._element.find(f".//{{{A}}}bodyPr").set("vert", "vert270")
pic = s.shapes.add_picture(TMP + "/logo.png", Emu(9800000), Emu(6100000), Emu(2000000), Emu(600000))
note(s, "Erwartet: Feld wird auf den sichtbaren Teil gekürzt; Warnung bei überlangem Wort; vertikaler Text bleibt unverändert.")

# 11 ── Ausgeblendete Folie mit Bild-Hintergrund (Folien-bg als Bild, gekachelt)
s = prs.slides.add_slide(L_TITLE_ONLY)
s.shapes.title.text = "11 · Ausgeblendet, Bild als Folienhintergrund"
rid = s.part.get_or_add_image_part(foto)[1]
set_xml(s._element.find(f"{{{P}}}cSld"), f'<p:bg><p:bgPr><a:blipFill dpi="0" rotWithShape="1"><a:blip r:embed="{rid}"><a:lum bright="20000" contrast="-20000"/></a:blip><a:srcRect/><a:stretch><a:fillRect/></a:stretch></a:blipFill><a:effectLst/></p:bgPr></p:bg>', before=s._element.find(f"{{{P}}}cSld")[0])
s._element.set("show", "0")
note(s, "Erwartet: wird trotz 'ausgeblendet' verarbeitet; Bild aufgehellt (lum).")

# 12 ── Leerer Platzhalter + Fußzeile/Foliennummer + Kommentarfeld ohne Text
s = prs.slides.add_slide(L_TITLE_CONTENT)
s.shapes.title.text = "12 · Leerer Inhaltsplatzhalter"
s.shapes.add_picture(TMP + "/logo.png", Emu(9800000), Emu(6100000), Emu(2000000), Emu(600000))
note(s, "Erwartet: leerer Platzhalter wird entfernt (kein 'Text hier eingeben' in ProPresenter).")

prs.save(out)
print("ok", out)
