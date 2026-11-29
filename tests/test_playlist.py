"""Characterization tests of the playlist generation (T07).

A mocked ChurchTools plan (tests/fixtures/ct/*) goes through the real endpoints
`GET /api/ct/events/<id>/plan` and `POST /api/playlist`. The ProPresenter library is built in tmp_path at
test time by exporting the fixture songs with the existing export code (no dependency on golden .pro
files). The resulting .proPlaylist is parsed, random uuid4 values and tmp paths are normalised, and the
result is compared with tests/fixtures/golden/playlist_*.json.

Regenerate the golden files (only after checking the diff!) with
    SONGBRIDGE_UPDATE_GOLDEN=1 python -m pytest tests/test_playlist.py
"""

from __future__ import annotations

import io
import json
import os
import re
import struct
import sys
import time
import zipfile
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

import pytest
from flask.testing import FlaskClient
from google.protobuf.json_format import MessageToDict

from songbridge import app as app_module
from songbridge import churchtools
from songbridge.propresenter import export, playlist
from songbridge.songs.sng import read_sng

# isort: split
import macros_pb2  # noqa: E402  (on sys.path through songbridge.propresenter.proto)
import presentation_pb2  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CT = FIXTURES / "ct"
GOLDEN = FIXTURES / "golden"
UPDATE_GOLDEN = os.environ.get("SONGBRIDGE_UPDATE_GOLDEN") == "1"
EVENT_ID = 4711
CT_URL = "https://ct.example.invalid"

# Golden files describe the macOS/Linux output (Windows writes other paths and platform ids, and the
# local time zone cannot be set there); the Windows variant is covered by test_windows_paths_and_platform.
posix_only = pytest.mark.skipif(sys.platform.startswith("win"), reason="golden files describe the non-Windows output")

# Made-up macro ids. The rule for „Predigt“ still carries an old id: it is mapped by name.
MACRO_LICHT_AN = "11111111-1111-4111-8111-111111111111"
MACRO_KAMERA = "22222222-2222-4222-8222-222222222222"
MACRO_KAMERA_OLD = "22222222-0000-4000-8000-000000000000"
MACRO_LICHT_AUS = "33333333-3333-4333-8333-333333333333"
MACRO_GONE = "44444444-4444-4444-8444-444444444444"
MACRO_RULES = [
    {"match": "Begrüßung", "uuid": MACRO_LICHT_AN, "name": "Licht an", "mode": "header"},
    {"match": "predigt", "uuid": MACRO_KAMERA_OLD, "name": "Kamera Kanzel", "mode": "slide-before"},
    {"match": "Segen", "uuid": MACRO_LICHT_AUS, "name": "Licht aus", "mode": "slide-after"},
    {"match": "Segen", "uuid": MACRO_GONE, "name": "Gibt es nicht mehr", "mode": "header"},
]
MACROS = [("Licht an", MACRO_LICHT_AN), ("Kamera Kanzel", MACRO_KAMERA), ("Licht aus", MACRO_LICHT_AUS)]

# (fixture .sng, library, presentation name, CCLI override)
LIBRARY = [
    ("einsprachig.sng", "Songs", "Morgenlicht über dem Feld", None),
    ("zweisprachig.sng", "Songs", "Brücke aus Licht", None),
    ("umlaute.sng", "Songs", "Größer als die Nacht", None),
    ("bom.sng", "Songs", "Mit BOM und Folienwechsel", None),
    ("manuell.sng", "Songs", "Das Gebet des Herrn", "7113062"),  # Vaterunser, found by its CCLI number
    ("einsprachig.sng", "Import", "Morgenlicht über dem Feld", None),  # lower priority duplicate
]

_UUID_RE = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")


# ------------------------------------------------------------------------------ helpers


def _load(name: str) -> Any:
    return json.loads((CT / name).read_text(encoding="utf-8"))


def tiny_png(width: int = 4, height: int = 2) -> bytes:
    """Valid PNG (grey pixels) – SongBridge only reads the size from its header."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def default_include(row: dict, settings: dict) -> bool:
    """Python copy of defaultInclude() in songbridge/web/index.html (which rows the UI ticks)."""
    if row.get("auto") == "vaterunser":
        return bool(settings["add_lords_prayer"])
    if row.get("auto") == "stille":
        return bool(settings["add_silence"]) and not row.get("error")
    if row.get("auto") == "pdf":
        return bool(settings["convert_pdfs"])
    if row["type"] == "macro":
        return True
    if settings.get("macros_enabled") is not False and any(m.get("on") for m in row.get("macros") or []):
        return True
    if row["type"] == "media":
        return not row.get("error")
    if row.get("before") and not settings["include_before"]:
        return False
    if row["type"] == "normal":
        return bool(settings["include_items"])
    return True


def ui_items(rows: list[dict], settings: dict) -> list[dict]:
    """Body items like the UI sends them to POST /api/playlist (index.html, #pl-start)."""
    out = []
    for r in rows:
        match = r.get("match") or {}
        rel = (match.get("doc") or {}).get("rel", "")
        out.append({"type": r["type"], "title": r["title"], "include": default_include(r, settings),
                    "rel": rel if r["type"] == "song" else "", "media": r.get("media"), "auto": r.get("auto") or "",
                    "macros": r.get("macros") or [], "macro": r.get("macro"), "tech_note": r.get("tech_note") or ""})
    return out


class FakeResponse:
    def __init__(self, status_code: int, payload: Any = None, content: bytes = b"") -> None:
        self.status_code = status_code
        self._payload = payload
        self.content = content
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("no JSON")
        return self._payload

    def iter_content(self, chunk_size: int = 1) -> Iterator[bytes]:
        yield self.content

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeSession:
    """Answers the ChurchTools API calls of ChurchToolsClient from tests/fixtures/ct (no network)."""

    def __init__(self, png: bytes) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[str] = []
        self.event = _load("event_gottesdienst.json")
        self.agenda = _load("plan_gottesdienst.json")
        self.groups = _load("servicegroups.json")
        self.meta = _load("files_meta.json")
        self.png = png

    def get(self, url: str, params: Any = None, timeout: float | None = None, stream: bool = False) -> FakeResponse:
        self.calls.append(url)
        api = f"{CT_URL}/api/"
        if url == f"{CT_URL}/files/801/download":
            return FakeResponse(200, content=self.png)
        if not url.startswith(api):
            return FakeResponse(404, {"message": "unbekannt"})
        path = url[len(api):]
        if path == f"events/{EVENT_ID}/agenda":
            return FakeResponse(200, {"data": self.agenda})
        if path == f"events/{EVENT_ID}":
            return FakeResponse(200, {"data": self.event})
        if path == "servicegroups":
            return FakeResponse(200, {"data": self.groups})
        m = re.fullmatch(r"files/(\d+)/meta", path)
        if m and m.group(1) in self.meta:
            return FakeResponse(200, {"data": self.meta[m.group(1)]})
        return FakeResponse(404, {"message": "nicht gefunden"})


# ------------------------------------------------------------------------------ fixtures


@pytest.fixture(autouse=True)
def berlin_time() -> Iterator[None]:
    """Start times and the playlist name use the local time zone."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Berlin"
    if hasattr(time, "tzset"):
        time.tzset()
    yield
    if old is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = old
    if hasattr(time, "tzset"):
        time.tzset()


@pytest.fixture
def show_root(tmp_path: Path) -> Path:
    """Fake ProPresenter workspace: Libraries/<Bibliothek>/<Name>.pro exported from the fixture songs."""
    root = tmp_path / "ProPresenter"
    for sng, library, name, ccli in LIBRARY:
        song = read_sng(FIXTURES / "sng" / sng)
        if ccli:
            song.ccli = ccli
        _, data = export.song_to_pro(song, export.ExportStyle(), key=f"{library}/{sng}/{name}", name=name)
        target = root / "Libraries" / library / f"{export.file_stem(name)}.pro"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


@pytest.fixture
def macros_file(tmp_path: Path) -> Path:
    doc = macros_pb2.MacrosDocument()
    for name, ident in MACROS:
        m = doc.macros.add()
        m.uuid.string = ident
        m.name = name
        m.color.red, m.color.green, m.color.blue, m.color.alpha = 1, 0.5, 0, 1
    path = tmp_path / "Macros"
    path.write_bytes(doc.SerializeToString())
    return path


@pytest.fixture
def silence_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "stille"
    folder.mkdir()
    (folder / "Stille 1.png").write_bytes(tiny_png(8, 6))
    return folder


@pytest.fixture
def settings(show_root: Path, macros_file: Path, silence_dir: Path) -> playlist.PlaylistSettings:
    s = playlist.PlaylistSettings.from_dict({
        "show_root": str(show_root), "macros_file": str(macros_file), "silence_dir": str(silence_dir),
        "macro_rules": MACRO_RULES, "embed_songs": False,
    })
    playlist.save_settings(s)
    return s


@pytest.fixture
def ct_session(monkeypatch: pytest.MonkeyPatch) -> FakeSession:
    """Logged-in ChurchTools client whose HTTP session is FakeSession."""
    client = churchtools.ChurchToolsClient(CT_URL)
    session = FakeSession(tiny_png(16, 9))
    monkeypatch.setattr(client, "session", session)
    monkeypatch.setattr(app_module.ct, "client", client)
    monkeypatch.setattr(app_module.ct, "user", "Test Person")
    return session


def get_plan(client: FlaskClient) -> dict:
    resp = client.get(f"/api/ct/events/{EVENT_ID}/plan",
                      query_string={"name": "Gottesdienst", "start": "2026-05-24T08:00:00Z"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    data: dict = resp.get_json()
    return data


def post_playlist(client: FlaskClient, plan: dict, settings: dict, name: str | None = None) -> tuple[Any, bytes]:
    body = {"name": name or plan["playlistName"], "settings": settings, "items": ui_items(plan["items"], settings)}
    resp = client.post("/api/playlist", json=body)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp, resp.get_data()


# ------------------------------------------------------------------------------ normalising


def known_uuids(root: Path) -> dict[str, str]:
    """Stable ids that may stay readable in the expectation: arrangements of the library, macros."""
    known = {ident.upper(): f"<MACRO {name}>" for name, ident in MACROS}
    for doc in playlist.scan_library(root):
        pres = presentation_pb2.Presentation()
        pres.ParseFromString((root / doc.rel).read_bytes())
        known[pres.selected_arrangement.string.upper()] = f"<ARRANGEMENT {playlist.nfc(doc.rel)}>"
    return known


def normalize(value: Any, root: Path, known: dict[str, str], seen: dict[str, str] | None = None) -> Any:
    """uuid4 -> <UUID n> (numbered by first appearance), tmp workspace path -> <SHOW_ROOT>."""
    seen = {} if seen is None else seen
    if isinstance(value, dict):
        return {k: normalize(v, root, known, seen) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v, root, known, seen) for v in value]
    if isinstance(value, str):
        value = value.replace(quote(str(root), safe="/"), "<SHOW_ROOT>").replace(str(root), "<SHOW_ROOT>")

        def repl(m: re.Match[str]) -> str:
            key = m.group(0).upper()
            if key in known:
                return known[key]
            return seen.setdefault(key, f"<UUID {len(seen) + 1}>")
        return _UUID_RE.sub(repl, value)
    return value


def bundle_summary(zf: zipfile.ZipFile) -> dict:
    """Files next to `data`: presentations as name/notes/actions, other files by size."""
    out: dict[str, Any] = {}
    for info in zf.infolist():
        if info.filename == "data":
            continue
        raw = zf.read(info)
        if info.filename.endswith(".pro"):
            pres = presentation_pb2.Presentation()
            pres.ParseFromString(raw)
            out[info.filename] = {
                "name": pres.name,
                "notes": pres.notes,
                "ccli": pres.ccli.song_number,
                "cues": [[{"type": type(a).ActionType.Name(a.type), "name": a.name, "label": a.label.text,
                           "macro": a.macro.identification.parameter_uuid.string,
                           "media": a.media.element.url.local.path}
                          for a in cue.actions] for cue in pres.cues],
            } if not pres.ccli.song_number and not pres.ccli.song_title else {
                "name": pres.name, "notes": pres.notes, "ccli": pres.ccli.song_number, "cues": len(pres.cues)}
        else:
            out[info.filename] = {"bytes": len(raw)}
    return out


def describe(body: bytes, root: Path) -> dict:
    """.proPlaylist -> JSON-able description with normalised ids and paths."""
    doc = playlist.read_proplaylist(body)
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        bundle = bundle_summary(zf)
    data = MessageToDict(doc, preserving_proto_field_name=True)
    return normalize({"playlist": data, "bundle": bundle}, root, known_uuids(root))


def check_golden(name: str, actual: Any) -> None:
    path = GOLDEN / name
    text = json.dumps(actual, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if UPDATE_GOLDEN:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert path.is_file(), f"{path} fehlt – mit SONGBRIDGE_UPDATE_GOLDEN=1 erzeugen"
    assert json.loads(path.read_text(encoding="utf-8")) == actual


def items_of(desc: dict) -> list[dict]:
    items: list[dict] = desc["playlist"]["root_node"]["playlists"]["playlists"][0]["items"]["items"]
    return items


# ------------------------------------------------------------------------------ end-to-end (golden)


@posix_only
def test_plan_rows_match_golden(client: FlaskClient, settings: playlist.PlaylistSettings,
                                ct_session: FakeSession, show_root: Path) -> None:
    plan = get_plan(client)
    check_golden("playlist_plan_rows.json", normalize(plan, show_root, known_uuids(show_root)))
    # ChurchTools was only asked what the plan needs (no download yet, links ignored).
    assert sorted(set(ct_session.calls)) == sorted({
        f"{CT_URL}/api/events/{EVENT_ID}/agenda", f"{CT_URL}/api/events/{EVENT_ID}", f"{CT_URL}/api/servicegroups",
        f"{CT_URL}/api/files/801/meta", f"{CT_URL}/api/files/802/meta", f"{CT_URL}/api/files/803/meta"})


@posix_only
def test_playlist_matches_golden(client: FlaskClient, settings: playlist.PlaylistSettings,
                                 ct_session: FakeSession, show_root: Path) -> None:
    plan = get_plan(client)
    resp, body = post_playlist(client, plan, settings.to_dict())
    notes = json.loads(unquote(resp.headers["X-Playlist-Notes"]))
    assert resp.headers["Content-Disposition"].startswith("attachment;")
    desc = {**describe(body, show_root), "notes": notes, "items_header": int(resp.headers["X-Playlist-Items"])}
    check_golden("playlist_gottesdienst.json", desc)


@posix_only
def test_playlist_embed_songs_matches_golden(client: FlaskClient, settings: playlist.PlaylistSettings,
                                             ct_session: FakeSession, show_root: Path) -> None:
    plan = get_plan(client)
    _, body = post_playlist(client, plan, {**settings.to_dict(), "embed_songs": True})
    desc = describe(body, show_root)
    check_golden("playlist_gottesdienst_embed.json", desc)


# ------------------------------------------------------------------------------ end-to-end (rules)


def _playlist(client: FlaskClient, settings: dict, show_root: Path) -> tuple[list[dict], dict, list[str]]:
    plan = get_plan(client)
    resp, body = post_playlist(client, plan, settings)
    desc = describe(body, show_root)
    return items_of(desc), desc["bundle"], json.loads(unquote(resp.headers["X-Playlist-Notes"]))


def test_headers_colours_and_order(client: FlaskClient, settings: playlist.PlaylistSettings,
                                   ct_session: FakeSession, show_root: Path) -> None:
    items, _, _ = _playlist(client, settings.to_dict(), show_root)
    names = [i["name"] for i in items]
    assert names == [
        "Ankündigungen",                       # file at the event: on top, no header of its own
        "Vor dem Gottesdienst",                # before the service (include_before)
        "Begrüßung",                           # header with macro
        "Morgenlicht über dem Feld",
        "Brücke aus Licht",                    # arrangement „In G“ not in library -> plain title
        "Das Gebet des Herrn",                 # Vaterunser via CCLI number; „Gebet und Vater-unser“ is normal -> left out
        "Größer als die Nacht",                # normalised match („!“)
        "Kamera Kanzel",                       # macro slide before „Predigt“
        "Predigt",
        "Stille-Bild",                         # „Moment der Stille“ itself is normal -> left out
        "Ein Lied, das es nicht gibt (fehlt in ProPresenter)",
        "Segen",
        "Licht aus",                           # macro slide after „Segen“
        "Nicht übernommene Dateien: Ablauf für Moderation.docx, Handzettel.pdf",
    ]
    colours = {i["name"]: i["header"]["color"] for i in items if "header" in i}
    red = {"red": 1.0, "alpha": 1.0}
    orange = {"red": 1.0, "green": pytest.approx(149 / 255), "alpha": 1.0}
    assert colours == {"Vor dem Gottesdienst": red, "Begrüßung": red, "Predigt": red, "Segen": red,
                       "Ein Lied, das es nicht gibt (fehlt in ProPresenter)": orange,
                       "Nicht übernommene Dateien: Ablauf für Moderation.docx, Handzettel.pdf": orange}


def test_custom_colours_and_normal_items(client: FlaskClient, settings: playlist.PlaylistSettings,
                                         ct_session: FakeSession, show_root: Path) -> None:
    s = {**settings.to_dict(), "header_color": "#000080", "item_color": "#00FF00", "include_items": True}
    items, _, _ = _playlist(client, s, show_root)
    colours = {i["name"]: i["header"]["color"] for i in items if "header" in i}
    navy = {"blue": pytest.approx(128 / 255), "alpha": 1.0}
    green = {"green": 1.0, "alpha": 1.0}
    assert colours["Begrüßung"] == navy
    assert colours["Countdown"] == colours["Gebet und Vater-unser"] == colours["Moment der Stille"] == green


def test_macro_rules(client: FlaskClient, settings: playlist.PlaylistSettings,
                     ct_session: FakeSession, show_root: Path) -> None:
    plan = get_plan(client)
    rows = {r["id"]: r for r in plan["items"]}
    # header: action at the header; the stale rule id is replaced by the id of the same name
    assert rows[103]["macros"] == [{"uuid": MACRO_LICHT_AN, "name": "Licht an", "on": True}]
    assert rows["macro-108-1"]["macro"] == {"uuid": MACRO_KAMERA, "name": "Kamera Kanzel"}
    assert rows["macro-108-1"]["position"] == "before"
    assert rows["macro-111-2"]["position"] == "after"
    assert "macros" not in rows[111]  # the rule whose macro no longer exists is dropped
    order = [r["id"] for r in plan["items"]]
    assert order.index("macro-108-1") == order.index(108) - 1
    assert order.index("macro-111-2") == order.index(111) + 1

    items, bundle, _ = _playlist(client, settings.to_dict(), show_root)
    header = next(i for i in items if i["name"] == "Begrüßung")["header"]
    assert [(a["type"], a["macro"]["identification"]["parameter_uuid"]["string"],
             a["macro"]["identification"]["parameter_name"]) for a in header["actions"]] == [
        ("ACTION_TYPE_MACRO", "<MACRO Licht an>", "Licht an")]
    kamera = next(i for i in items if i["name"] == "Kamera Kanzel")
    assert kamera["presentation"]["document_path"]["local"]["path"] == "Libraries/Ablaufplan/Kamera Kanzel.pro"
    assert [a["type"] for a in bundle["Kamera Kanzel.pro"]["cues"][0]] == [
        "ACTION_TYPE_PRESENTATION_SLIDE", "ACTION_TYPE_MACRO"]
    assert bundle["Kamera Kanzel.pro"]["cues"][0][1]["macro"] == "<MACRO Kamera Kanzel>"


def test_macros_disabled(client: FlaskClient, settings: playlist.PlaylistSettings,
                         ct_session: FakeSession, show_root: Path) -> None:
    items, bundle, _ = _playlist(client, {**settings.to_dict(), "macros_enabled": False}, show_root)
    names = [i["name"] for i in items]
    assert "Kamera Kanzel" not in names and "Licht aus" not in names
    assert "actions" not in next(i for i in items if i["name"] == "Begrüßung")["header"]
    assert not any(n.startswith(("Kamera", "Licht")) for n in bundle)


def test_missing_song_left_out(client: FlaskClient, settings: playlist.PlaylistSettings,
                               ct_session: FakeSession, show_root: Path) -> None:
    items, _, notes = _playlist(client, {**settings.to_dict(), "missing_as_header": False}, show_root)
    assert not any("Ein Lied, das es nicht gibt" in i["name"] for i in items)
    assert "„Ein Lied, das es nicht gibt“ nicht in der ProPresenter-Bibliothek gefunden – weggelassen." in notes


def test_lords_prayer_and_silence_off(client: FlaskClient, settings: playlist.PlaylistSettings,
                                      ct_session: FakeSession, show_root: Path) -> None:
    s = {**settings.to_dict(), "add_lords_prayer": False, "add_silence": False, "include_before": False}
    items, bundle, _ = _playlist(client, s, show_root)
    names = [i["name"] for i in items]
    assert "Das Gebet des Herrn" not in names and "Stille-Bild" not in names
    assert "Vor dem Gottesdienst" not in names
    assert "Stille-Bild.pro" not in bundle


def test_embed_songs_bundle(client: FlaskClient, settings: playlist.PlaylistSettings,
                            ct_session: FakeSession, show_root: Path) -> None:
    plan = get_plan(client)
    _, off = post_playlist(client, plan, settings.to_dict())
    _, on = post_playlist(client, plan, {**settings.to_dict(), "embed_songs": True})
    songs = {"Morgenlicht über dem Feld.pro", "Brücke aus Licht.pro", "Das Gebet des Herrn.pro",
             "Größer als die Nacht.pro"}
    with zipfile.ZipFile(io.BytesIO(off)) as zf:
        assert not songs & set(zf.namelist())
    with zipfile.ZipFile(io.BytesIO(on)) as zf:
        assert songs <= set(zf.namelist())
        morgen = presentation_pb2.Presentation()
        morgen.ParseFromString(zf.read("Morgenlicht über dem Feld.pro"))
        assert morgen.notes == "Mikro 2 an"  # Technik note only, not the Musik note
        # songs without a Technik note are packed unchanged
        assert zf.read("Brücke aus Licht.pro") == (show_root / "Libraries/Songs/Brücke aus Licht.pro").read_bytes()
    # the playlist document itself is the same, apart from random ids
    assert describe(off, show_root)["playlist"] == describe(on, show_root)["playlist"]


def test_silence_without_folder(client: FlaskClient, settings: playlist.PlaylistSettings,
                                ct_session: FakeSession, show_root: Path) -> None:
    playlist.save_settings(playlist.PlaylistSettings.from_dict({**settings.to_dict(), "silence_dir": ""}))
    plan = get_plan(client)
    row = next(r for r in plan["items"] if r.get("auto") == "stille")
    assert row["error"] == "Ordner für Stille-Bilder unter Einstellungen festlegen."
    assert row["media"] == {"source": "silence", "kind": "image", "count": 0}
    items = ui_items(plan["items"], settings.to_dict())
    assert next(i for i in items if i["auto"] == "stille")["include"] is False
    for i in items:  # ticked by hand anyway -> skipped with a note
        if i["auto"] == "stille":
            i["include"] = True
    resp = client.post("/api/playlist", json={"name": "X", "settings": settings.to_dict(), "items": items})
    notes = json.loads(unquote(resp.headers["X-Playlist-Notes"]))
    assert "„Stille-Bild“: keine Stille-Bilder (Ordner unter Einstellungen festlegen) – übersprungen." in notes


def test_library_priority_and_candidates(client: FlaskClient, settings: playlist.PlaylistSettings,
                                         ct_session: FakeSession) -> None:
    plan = get_plan(client)
    morgen = next(r for r in plan["items"] if r["id"] == 104)
    assert morgen["match"]["doc"]["rel"] == "Libraries/Songs/Morgenlicht über dem Feld.pro"
    assert [c["rel"] for c in morgen["match"]["candidates"]] == ["Libraries/Import/Morgenlicht über dem Feld.pro"]
    assert morgen["tech_note"] == "Mikro 2 an"


def test_plan_needs_login(client: FlaskClient, settings: playlist.PlaylistSettings) -> None:
    resp = client.get(f"/api/ct/events/{EVENT_ID}/plan")
    assert resp.status_code == 401
    assert resp.get_json() == {"error": "Bitte zuerst unter Einstellungen bei ChurchTools anmelden.", "needsLogin": True}


def test_empty_playlist_rejected(client: FlaskClient, settings: playlist.PlaylistSettings) -> None:
    resp = client.post("/api/playlist", json={"name": "Leer", "items": []})
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Der Ablaufplan ist leer."}
    resp = client.post("/api/playlist", json={"name": "Leer", "items": [{"type": "normal", "title": "x", "include": False}]})
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Keine Einträge ausgewählt."}


# ------------------------------------------------------------------------------ module level


def test_rel_no_longer_in_library(settings: playlist.PlaylistSettings) -> None:
    rows = [{"type": "song", "title": "Weg", "rel": "Libraries/Songs/Weg.pro"}]
    entries, notes = playlist.playlist_entries(rows, settings, {})
    assert entries == []
    assert notes == ["„Weg“: Präsentation Libraries/Songs/Weg.pro nicht (mehr) in der Bibliothek – übersprungen."]


def test_lords_prayer_by_name_without_ccli(tmp_path: Path) -> None:
    root = tmp_path / "PP"
    lib = root / "Libraries" / "Songs"
    lib.mkdir(parents=True)
    song = read_sng(FIXTURES / "sng" / "manuell.sng")
    _, data = export.song_to_pro(song, export.ExportStyle(), key="vu", name="Vater Unser")
    (lib / "Vater Unser.pro").write_bytes(data)
    matcher = playlist.Matcher(playlist.scan_library(root), [])
    m = playlist.find_lords_prayer(matcher, root)
    assert (m.status, m.doc and m.doc.rel) == ("exact", "Libraries/Songs/Vater Unser.pro")
    assert playlist.find_lords_prayer(playlist.Matcher([], []), root).status == "missing"


def test_windows_paths_and_platform(monkeypatch: pytest.MonkeyPatch, show_root: Path) -> None:
    """Under Windows ProPresenter needs Windows paths, platform id and a nameless root node."""
    monkeypatch.setattr(playlist.sys, "platform", "win32")
    entries = [{"kind": "header", "name": "Kopf", "color": "#ff0000"},
               {"kind": "presentation", "name": "Brücke aus Licht", "rel": "Libraries/Songs/Brücke aus Licht.pro"}]
    doc = playlist.build_playlist("Test", entries, show_root)
    assert doc.application_info.platform == type(doc.application_info).PLATFORM_WINDOWS
    assert doc.application_info.platform_version.major_version == 10
    assert doc.root_node.name == "" and not doc.root_node.expanded
    url = doc.root_node.playlists.playlists[0].items.items[1].presentation.document_path
    assert url.platform == type(url).PLATFORM_WIN32
    assert url.absolute_string.endswith(r"Libraries\Songs\Brücke aus Licht.pro")
    assert url.local.path == "Libraries/Songs/Brücke aus Licht.pro"
