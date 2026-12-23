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
    return check_pptx.check_package(out) + check_pptx.compare(src, out, rep.splits)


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
