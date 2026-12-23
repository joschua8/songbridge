"""Der Prüfer für echte Lieder muss gute Lieder durchlassen und kaputte erkennen."""

from __future__ import annotations

import shutil

import check_songs
import pytest
from songs import sng, write_pro

GOOD = [("Verse 1", ["erste Zeile", "zweite Zeile"]), ("Chorus 1", ["(2x)", "alle singen", "alle singen"])]


def _save(folder, name, text):
    (folder / f"{name}.sng").write_text("\ufeff" + text, encoding="utf-8", newline="")


def test_good_songs_pass(tmp_path, capsys):
    _save(tmp_path, "gut", sng("Gut", GOOD, order="Verse 1,Chorus 1,Verse 1", Author="Erika  Beispiel", CCLI="1"))
    _save(tmp_path, "ohne Namen", "#Title=X\n---\neins\n---\nzwei\n---\neins\n")
    assert check_songs.main([str(tmp_path)]) == 0
    assert "2 Lieder geprüft: 2 richtig" in capsys.readouterr().out


@pytest.mark.parametrize("damage", ["lose", "move"])
def test_faulty_export_is_noticed(tmp_path, monkeypatch, damage):
    from songbridge.propresenter import export
    _save(tmp_path, "gut", sng("Gut", GOOD))
    real = export.section_slides

    def broken(section, lang_count, style):
        slides = real(section, lang_count, style)
        slides[0] = slides[0][:-1] if damage == "lose" and section.label == "Verse 1" else slides[0][::-1]
        return slides

    monkeypatch.setattr(export, "section_slides", broken)
    assert check_songs.main([str(tmp_path)]) == 1


def test_third_language_is_reported(tmp_path):
    _save(tmp_path, "drei", sng("Drei", [("Verse 1", ["eins", "one", "uno"])], LangCount="3"))
    errors, _ = check_songs.check_song(tmp_path / "drei.sng")
    assert errors == ["Zeile fehlt: uno", "Zeilen stehen im falschen Abschnitt oder in anderer Folge",
                      "Reihenfolge der Abschnitte stimmt nicht"]


def test_library_check(tmp_path):
    a = write_pro(tmp_path / "Lied.pro", sng("Lied", [("Verse 1", ["a b", "c d", "e f"])]))
    shutil.copy(a, tmp_path / "Lied (2).pro")
    write_pro(tmp_path / "Lied (3).pro", sng("Lied", [("Verse 1", ["g h", "i j", "k l"])]))
    assert check_songs.check_duplicates(tmp_path) == (1, 1, [])
