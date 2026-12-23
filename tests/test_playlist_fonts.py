"""Playlist-Export ersetzt fehlende Schriften immer, auch wenn der frühere Schalter einmal ausgestellt wurde."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from urllib.parse import unquote

from songs import sng, write_pro

from songbridge import app as web
from songbridge import fonts
from songbridge.propresenter import playlist


def test_missing_font_is_replaced_even_if_old_switch_was_off(tmp_path, monkeypatch):
    settings = tmp_path / "font_settings.json"
    settings.write_text(json.dumps({"auto_replace": False, "overrides": {"Helvetica": "Ersatzschrift"}}), encoding="utf-8")
    monkeypatch.setattr(fonts, "SETTINGS_FILE", settings)
    face = {"family": "Ersatzschrift", "legacy_family": "Ersatzschrift", "style": "Regular", "full": "Ersatzschrift",
            "postscript": ["Ersatzschrift"], "weight": 400, "italic": False, "category": "sans", "file": ""}
    monkeypatch.setattr(fonts, "installed_fonts", lambda refresh=False: [face])

    library = tmp_path / "Libraries" / "Lieder"
    library.mkdir(parents=True)
    song = write_pro(library / "Morgen.pro", sng("Morgen", [("Verse 1", ["Früh am Morgen"])]))
    original = song.read_bytes()
    docs = playlist.scan_library(tmp_path)
    monkeypatch.setattr(web, "_library", lambda: (playlist.PlaylistSettings(embed_songs=True), tmp_path, docs))

    resp = web.app.test_client().post("/api/playlist", json={
        "name": "Test", "items": [{"type": "song", "title": "Morgen", "include": True, "rel": docs[0].rel}]})

    assert resp.status_code == 200, resp.get_json()
    notes = json.loads(unquote(resp.headers["X-Playlist-Notes"]))
    assert any("Helvetica" in n and "Ersatzschrift" in n for n in notes)
    with zipfile.ZipFile(io.BytesIO(resp.data)) as zf:
        packed = zf.read(next(n for n in zf.namelist() if Path(n).name == "Morgen.pro"))
    assert b"Ersatzschrift" in packed
    assert song.read_bytes() == original
