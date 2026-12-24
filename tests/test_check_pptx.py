"""Prüfer für viele PowerPoints: schwierige Testfolien bestehen, eingebaute Schäden werden erkannt."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import check_pptx
import pytest

from songbridge.pptx_prep import backends
from songbridge.pptx_prep.ooxml import Package, findall, q

pytest.importorskip("pptx")


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    """„Stolpersteine“: Folien mit allem, woran der ProPresenter-Import scheitern kann."""
    path = tmp_path_factory.mktemp("decks") / "Stolper steine.pptx"
    subprocess.run([sys.executable, str(Path(__file__).with_name("make_stolpersteine.py")), str(path)], check=True)
    return path


@pytest.fixture(scope="module")
def prepared(deck, tmp_path_factory):
    out = tmp_path_factory.mktemp("fertig") / "x_propresenter.pptx"
    res = check_pptx.check_file(deck, deck.name, out, out.parent / "bilder" / "001", "")
    return deck, out, res


def test_difficult_deck_passes(prepared):
    _, _, res = prepared
    assert res.errors == []
    assert res.slides >= 10


def _damage(prepared, tmp_path, change):
    """Fertige Datei beschädigen und erneut mit dem Original vergleichen."""
    from songbridge.pptx_prep import Options, prepare
    src, _, _ = prepared
    out = tmp_path / "kaputt.pptx"
    rep = prepare(src, out, Options(renderer="python"), log=lambda m: None)
    pkg = Package.load(out)
    change(pkg)
    pkg.save(out)
    return check_pptx.check_package(out) + [str(f) for f in check_pptx.compare(src, out, rep.splits)]


def test_lost_text_is_found(prepared, tmp_path):
    def change(pkg):
        next(t for t in pkg.xml(pkg.slides()[0]).iter(q("a:t")) if t.text.strip()).text = ""
    assert any("Text verloren" in e for e in _damage(prepared, tmp_path, change))


def test_missing_slide_is_found(prepared, tmp_path):
    def change(pkg):
        last = findall(pkg.xml(pkg.presentation), "p:sldIdLst/p:sldId")[-1]
        last.getparent().remove(last)
    assert any("Folien statt" in e for e in _damage(prepared, tmp_path, change))


def test_missing_image_is_found(prepared, tmp_path):
    def change(pkg):
        name = next(n for n in pkg.order if "propresenter_hintergrund" in n)
        pkg.order.remove(name)
        del pkg.parts[name]
    assert any("fehlenden Teil" in e for e in _damage(prepared, tmp_path, change))


def test_box_outside_the_slide_is_found(prepared, tmp_path):
    def change(pkg):
        for part in pkg.slides():
            for off in pkg.xml(part).iter(q("a:off")):
                off.set("x", "99000000")
    assert any("ragt aus der Folie" in e for e in _damage(prepared, tmp_path, change))


def test_folder_run_reports_crash_and_keeps_originals(deck, tmp_path, monkeypatch):
    monkeypatch.setattr(check_pptx, "renderer", lambda: "")
    folder = tmp_path / "Predigten"
    (folder / "2026").mkdir(parents=True)
    good = folder / "2026" / "Gut & schön.pptx"
    good.write_bytes(deck.read_bytes())
    (folder / "kaputt.pptx").write_bytes(b"kein PowerPoint")
    (folder / "alt.ppt").write_bytes(b"")
    (folder / "~$offen.pptx").write_bytes(b"")
    assert check_pptx.main([str(folder), "--no-open", "--workers", "1"]) == 1
    assert good.read_bytes() == deck.read_bytes()
    out = tmp_path / "Predigten_pruefung"
    page = (out / "uebersicht.html").read_text(encoding="utf-8")
    assert "<b>2 Dateien</b>" in page and "Gut &amp; schön.pptx" in page and "alt.ppt" in page
    assert page.index("kaputt.pptx") < page.index("Gut &amp;")      # Fehler stehen oben
    assert [f.name for f in (out / "fertig").iterdir()] and len(list(folder.rglob("*"))) == 5


@pytest.mark.skipif(not backends.find_soffice(), reason="braucht LibreOffice")
def test_before_and_after_images(deck, tmp_path):
    res = check_pptx.check_file(deck, deck.name, tmp_path / "fertig" / "x.pptx", tmp_path / "bilder" / "001", "libreoffice")
    assert res.errors == []
    assert res.pairs and all((tmp_path / p.before).exists() and (tmp_path / p.after).exists() for p in res.pairs)


def _upload(client, deck):
    with deck.open("rb") as f:
        resp = client.post("/api/pptx/propresenter", data={"file": (f, deck.name)})
    assert resp.status_code == 200
    return resp.headers["X-Check-Id"]


def test_app_shows_flagged_slides_first(deck, monkeypatch):
    """Eine leere Folie und eine stark veränderte fallen auf, die unveränderten stehen dahinter."""
    from PIL import Image

    from songbridge import app as appmod
    from songbridge.pptx_prep import check
    client = appmod.app.test_client()
    check_id = _upload(client, deck)
    _folder, src, _dst, rep = appmod._prepared[check_id]
    split = {first + i for _o, first, n, *_ in rep.splits for i in range(n)}
    plain = [s.number for s in rep.slides if s.number not in split]
    empty, changed = plain[0], plain[-1]
    half = Image.new("RGB", (96, 54), "white")
    half.paste("black", (0, 0, 48, 54))

    def render(path, _engine, _width):
        count = len(Package.load(path).slides())
        images = dict.fromkeys(range(1, count + 1), half)
        if path != src:
            images[empty] = Image.new("RGB", (96, 54), "white")
            images[changed] = half.rotate(180)
        return images

    monkeypatch.setattr(check, "renderer", lambda: "libreoffice")
    monkeypatch.setattr(check, "render", render)
    data = client.get(f"/api/pptx/check/{check_id}").get_json()
    assert (data["engine"], data["problem"], data["general"]) == ("libreoffice", "", [])
    assert sorted(s["slide"] for s in data["slides"]) == [s.number for s in rep.slides]
    by_slide = {s["slide"]: s for s in data["slides"]}
    assert data["slides"][0]["slide"] == empty
    assert {"text": "Nach der Aufbereitung leer", "error": True} in by_slide[empty]["findings"]
    assert {"text": "Sieht deutlich anders aus als vorher", "error": False} in by_slide[changed]["findings"]
    assert all(s["before"].startswith("data:image/jpeg;base64,") and s["after"] for s in data["slides"])
    flagged = [s["flagged"] for s in data["slides"]]
    assert by_slide[empty]["flagged"] and by_slide[changed]["flagged"]
    assert flagged == sorted(flagged, reverse=True)
    # Originalnummern laufen trotz aufgeteilter Animationen lückenlos weiter
    count = len(Package.load(deck).slides())
    assert sorted({s["original"] for s in data["slides"]}) == list(range(1, count + 1))


def test_app_comparison_without_images(deck, monkeypatch):
    from songbridge import app as appmod
    from songbridge.pptx_prep import check
    client = appmod.app.test_client()
    check_id = _upload(client, deck)
    monkeypatch.setattr(check, "renderer", lambda: "")
    data = client.get(f"/api/pptx/check/{check_id}").get_json()
    assert data["engine"] == "" and data["slides"] and not any(s["before"] for s in data["slides"])

    def fails(*_args):
        raise RuntimeError("abgestürzt")
    monkeypatch.setattr(check, "renderer", lambda: "libreoffice")
    monkeypatch.setattr(check, "render", fails)
    data = client.get(f"/api/pptx/check/{check_id}").get_json()
    assert "abgestürzt" in data["problem"] and data["slides"]


def test_app_keeps_only_the_last_files(deck, monkeypatch):
    from songbridge import app as appmod
    monkeypatch.setattr(appmod, "_prepared", {})
    monkeypatch.setattr(appmod, "_PREPARED_LIMIT", 1)
    client = appmod.app.test_client()
    first = _upload(client, deck)
    folder = Path(appmod._prepared[first][0].name)
    assert folder.exists()
    second = _upload(client, deck)
    assert list(appmod._prepared) == [second] and not folder.exists()
    assert client.get(f"/api/pptx/check/{first}").status_code == 410


def test_replaced_font_alone_does_not_flag_a_slide():
    """Sonst wäre bei einer fehlenden Schrift jede Folie auffällig; die Warnung dazu steht schon über dem Bericht."""
    from songbridge.pptx_prep import Report, check
    from songbridge.pptx_prep.process import SlideReport
    rep = Report(Path("a"), Path("b"), slides=[SlideReport(1), SlideReport(2, shrunk=[("Titel", 0.6, True)])],
                 missing=[{"name": "Kelpt", "replacement": "Arial", "slides": [1, 2]}])
    slides = check.to_json(check.Result(check.report_notes(rep)), rep)["slides"]
    assert [(s["slide"], s["flagged"]) for s in slides] == [(2, True), (1, False)]
    assert slides[1]["findings"] == [{"text": "Schrift „Kelpt“ durch „Arial“ ersetzt", "error": False}]
