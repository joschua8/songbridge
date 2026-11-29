# SongBridge – Arbeitspakete (Phase 2)

Stand: 29.11.2026 · Grundlage: `docs/architecture.md` · Jedes Paket ≤ ca. 1 Stunde, eigener Commit,
danach `ruff check . && mypy && python -m pytest` grün (ab T03).

Legende: **∥** = kann parallel zu den genannten Paketen laufen (getrennte Dateien/Module).
**OK** = braucht Joschuas Freigabe (Release-Prozess).

## Phase 0 – Qualitäts-Grundlage (US-0)

- [x] **T01 Tooling-Konfiguration**
  - Beschreibung: `pyproject.toml` mit pytest-, ruff- und mypy-Abschnitt laut architecture.md 3.1;
    `requirements-dev.txt` (pytest, ruff, mypy, types-requests, types-protobuf). Leerer
    `tests/test_placeholder.py`, damit pytest läuft.
  - Dateien: `pyproject.toml`, `requirements-dev.txt`, `tests/test_placeholder.py`
  - AK: AK-0.1 (Befehle existieren)
  - Abhängig: –

- [x] **T02 Ruff grün**
  - Beschreibung: `ruff check .` auf Bestand; nur sichere Autofixes (`--fix` ohne `--unsafe-fixes`),
    Rest von Hand oder mit `# noqa: <Code>  # Grund`. Kein Verhalten ändern, kein Umformatieren.
  - Dateien: `songbridge/**/*.py` (ohne `proto/`), `packaging/main.py`
  - AK: AK-0.1
  - Abhängig: T01 · ∥ T04, T27

- [x] **T03 mypy grün**
  - Beschreibung: Overrides für `*_pb2`, `pymupdf`/`fitz`, `keyring`; Funde minimal beheben oder
    gezielt `# type: ignore[code]` mit Grund. Strikt-Override für die (noch leeren) neuen Module
    schon eintragen.
  - Dateien: `pyproject.toml`, `songbridge/**/*.py`
  - AK: AK-0.1
  - Abhängig: T02 (gleiche Dateien)

- [x] **T04 Test-Infrastruktur**
  - Beschreibung: `tests/conftest.py` (Umgebungsvariablen vor Import, `PATH_ATTRS`, Fixtures
    `data_dir`, `client`, Speicher-`keyring`), Ordner `tests/fixtures/{sng,freetext,settings,ct,golden}`
    mit 4–6 Beispiel-Liedern (einsprachig, zweisprachig, Umlaute, cp1252, BOM, manuelles Lied).
    `tests/test_smoke.py`: `GET /api/config` liefert 200, nichts wird außerhalb `tmp_path` geschrieben.
  - Dateien: `tests/conftest.py`, `tests/fixtures/**`, `tests/test_smoke.py`
  - AK: AK-0.1, AK-0.2
  - Abhängig: T01 · ∥ T02, T03, T27

- [x] **T05 Tests: .sng- und Freitext-Parser**
  - Beschreibung: Charakterisierung von `parse_sng`, `read_sng`, `build_sng` (Rundreise),
    `parse_freetext`, `detect_bilingual`, `norm_title`, `song_to_freetext` anhand der Fixtures.
  - Dateien: `tests/test_sng.py`, `tests/test_freetext.py`, `tests/fixtures/freetext/*`
  - AK: AK-0.2, AK-0.4
  - Abhängig: T04 · ∥ T06, T07, T08, T09

- [x] **T06 Golden Master für den .pro-Export**
  - Beschreibung: `tests/tools/make_golden.py` erzeugt `.pro`/`.json` je Fixture für Standardstil
    und 2–3 Varianten (zweisprachig, Kontur, `title_center=false`). `tests/test_export.py`: Datei
    ist gültiges Protobuf (`presentation_pb2` parst), Titelfolie vorhanden, Schrift/Größe/Farbe im RTF,
    byte-gleich zum Golden Master. Golden-Dateien **jetzt** (vor jeder Export-Änderung) einchecken.
  - Dateien: `tests/tools/make_golden.py`, `tests/fixtures/golden/*`, `tests/test_export.py`
  - AK: AK-0.2, AK-0.4
  - Abhängig: T04 · ∥ T05, T07, T08, T09

- [x] **T07 Tests: Playlist-Erzeugung**
  - Beschreibung: nachgebauter Ablaufplan in `tests/fixtures/ct/plan_*.json`, Bibliothek aus
    Golden-`.pro` in `tmp_path`; Playlist erzeugen, Protobuf parsen, `uuid4` normalisieren, mit
    gespeicherter Erwartung vergleichen (Kopfzeilen, Farben, Makro-Regeln, fehlendes Lied).
  - Dateien: `tests/test_playlist.py`, `tests/fixtures/ct/*`, `tests/fixtures/golden/playlist_*`
  - AK: AK-0.2, AK-0.4
  - Abhängig: T04 · ∥ T05, T06, T08, T09

- [x] **T08 Tests: Laden/Speichern aller Einstellungsdateien**
  - Beschreibung: `export_settings.json`, `playlist_settings.json`, `app_settings.json`,
    `pp_aliases.json`, `credentials.json` – fehlend, leer, kein JSON, Liste statt Objekt, falsche
    Typen, unbekannte Felder; Rundreise speichern → laden; exakter Dateiinhalt (Einrückung,
    Sortierung) als Erwartung festhalten.
  - Dateien: `tests/test_settings_files.py`
  - AK: AK-0.2
  - Abhängig: T04 · ∥ T05, T06, T07, T09

- [x] **T09 Tests: bestehende Einstellungs-Endpunkte**
  - Beschreibung: Flask-Testclient für `GET/PUT /api/export/settings`, `PUT /api/playlist/settings`
    (inkl. Fehlertexte bei fehlenden Ordnern), `GET/PUT /api/settings`, `GET /api/config`,
    `PUT /api/update/settings`. Heutige Antworten als Erwartung.
  - Dateien: `tests/test_api_settings.py`
  - AK: AK-0.4
  - Abhängig: T04 · ∥ T05, T06, T07, T08

- [x] **T10 CI-Gate vor Build und Release** — freigegeben (29.11.)
  - Beschreibung: Job `checks` (ruff, mypy, pytest); `build: needs: [version, checks]`;
    `pytest -m "not slow"` in der Build-Matrix vor PyInstaller. Release unverändert an `build`.
  - Dateien: `.github/workflows/build.yml`
  - AK: AK-0.3
  - Abhängig: T03, T05, T06, T07, T08, T09

## Phase 1 – Gemeinsame Grundlage

- [x] **T11 Atomisches Schreiben**
  - Beschreibung: `songbridge/fileio.py` (`atomic_write_json`, `read_json_dict`); `save_style`,
    `playlist.save_settings`, `save_app_settings` (Modus 0600), Alias-Schreiben in
    `pp_duplicates_delete` darauf umstellen. Dateiinhalt bleibt byte-gleich (T08 grün).
    Test: Fehler beim `os.replace` lässt alte Datei unverändert.
  - Dateien: `songbridge/fileio.py`, `songbridge/propresenter/export.py`, `songbridge/propresenter/playlist.py`,
    `songbridge/app.py`, `tests/test_fileio.py`
  - AK: AK-1.6, AK-0.4
  - Abhängig: T08, T09

- [ ] **T12 App-Einstellungen in eigenes Modul**
  - Beschreibung: `load_app_settings`, `save_app_settings`, `load_aliases`, neu `save_aliases` nach
    `songbridge/app_settings.py`; `app.py` importiert sie (Namen in `app` bleiben erhalten).
  - Dateien: `songbridge/app_settings.py`, `songbridge/app.py`, `tests/conftest.py` (PATH_ATTRS)
  - AK: AK-1.2 (Voraussetzung), AK-0.4
  - Abhängig: T11

- [ ] **T13 Datenmodell Titelfolie**
  - Beschreibung: `TitleStyle` (alle Felder `None`), `ExportStyle.title`, `_title_style()` in
    `from_dict`, `effective_title_style()`. Tests: alte Datei ohne `title` lädt mit `None`;
    `to_dict` enthält `title` mit `null`; ungültige Werte → `None`.
  - Dateien: `songbridge/propresenter/export.py`, `tests/test_title_style.py`
  - AK: AK-2.3
  - Abhängig: T06, T11 · ∥ T12

- [ ] **T14 Titelformatierung im Export**
  - Beschreibung: `build_rtf` mit `effective_title_style()`, zusätzlicher Fonteintrag `\f4` bzw.
    Farbe nur bei Abweichung; `preview()` liefert `titleStyle`. Tests: Golden Master byte-gleich;
    `title.bold=true` → `\b` auf Titelfolie, Liedtextfolien unverändert; Schrift/Farbe/kursiv/
    Großbuchstaben; `bold=false` bei fettem Liedtext.
  - Dateien: `songbridge/propresenter/export.py`, `tests/test_title_style.py`
  - AK: AK-2.3, AK-0.4
  - Abhängig: T13

- [ ] **T15 Feldregister und strikte Validierung**
  - Beschreibung: `songbridge/settings_schema.py` (`Field`, `FIELDS`, `get_field`, `validate`,
    `describe`) für `format.*` (inkl. `title.*`, Hotkeys), `playlist.*` (inkl. `macro_rules`, Pfade),
    `general.*`. Tests: Vollständigkeit gegen Dataclass-Felder, Grenzen, Enums, Farben, Schriften,
    `null` nur bei `nullable`, kein `ct_token`.
  - Dateien: `songbridge/settings_schema.py`, `tests/test_settings_schema.py`
  - AK: AK-2.2, AK-2.4, AK-1.6
  - Abhängig: T12, T13

- [ ] **T16 Schema-Endpunkt und Revisionen**
  - Beschreibung: `songbridge/settings_store.py` (`read_section`, `write_section`, `rev`,
    `combined_rev`); `GET /api/settings/schema`; `rev` in `GET /api/export/settings` und
    `GET /api/playlist/library`; optionales `baseRev` → 409 in beiden PUTs. `apiVersion`/`app` in
    `GET /api/config`.
  - Dateien: `songbridge/settings_store.py`, `songbridge/app.py`, `tests/test_settings_store.py`,
    `tests/test_api_settings.py`
  - AK: AK-2.2, AK-2.7
  - Abhängig: T15

- [ ] **T17 Host-/Origin-Prüfung der API**
  - Beschreibung: `before_request` laut architecture.md 4.4. Tests: fremder Host → 403, fremder
    Origin bei POST → 403, eigener Origin/ohne Origin → ok, GET ohne Origin → ok.
  - Dateien: `songbridge/app.py`, `tests/test_api_guard.py`
  - AK: AK-2.1 (nur lokal), AK-2.5
  - Abhängig: T16 (gleiche Datei `app.py`) · Entscheidung E6

## Phase 2 – US-1 Konfigurationsdatei

- [ ] **T18 Bundle bauen, lesen, prüfen**
  - Beschreibung: `songbridge/config_bundle.py`: `read_state`, `build_bundle` (Allowlist),
    `parse_bundle` (Größe, JSON, `kind`, `format_version`, `MIGRATIONS`), `validate_bundle`
    (strikt, unbekannt → ignoriert, fehlend → Standard, Anmeldedaten verworfen). Fixtures:
    gültig v1, ohne Felder, neuere Version, fremdes JSON, kaputt, mit Token.
  - Dateien: `songbridge/config_bundle.py`, `tests/test_config_bundle.py`, `tests/fixtures/settings/bundle_*.json`
  - AK: AK-1.2, AK-1.3, AK-1.6, AK-1.7
  - Abhängig: T15 · ∥ T24, T25, T27

- [ ] **T19 Bundle vergleichen und anwenden**
  - Beschreibung: `diff`, `apply(incoming, sections, reason)` mit Backup nach
    `backup/einstellungen/`, Temp-Schreiben, Rücksichern bei Fehler (Test: simulierter Fehler beim
    2. `os.replace`), `ct_token` bleibt erhalten, `path_warnings`, `list_backups` (Aufbewahrung 30).
  - Dateien: `songbridge/config_bundle.py`, `tests/test_config_bundle_apply.py`
  - AK: AK-1.4, AK-1.5, AK-1.6, AK-1.8
  - Abhängig: T18, T16

- [ ] **T20 Endpunkte Sicherung**
  - Beschreibung: `GET /api/config-bundle/export`, `POST …/preview`, `POST …/apply` (409 bei
    geändertem `currentRev`), `GET …/backups`, `POST …/backups/<name>/preview`; `ct.clear()` bei
    geänderter Adresse/Benutzer. Test: Export → Import auf leerem Datenordner ergibt gleiche
    Einstellungen ohne Neustart.
  - Dateien: `songbridge/app.py`, `tests/test_api_config_bundle.py`
  - AK: AK-1.1, AK-1.2, AK-1.3, AK-1.4, AK-1.5, AK-1.6, AK-1.8
  - Abhängig: T19, T17

- [ ] **T21 UI: Karte „Sicherung & Wiederherstellung“**
  - Beschreibung: Karte am Ende des Einstellungs-Grids; Export-Button mit Ladezustand und
    Erfolgstext (enthalten/nicht enthalten); Import-Button mit verstecktem File-Input,
    Vorabprüfung Größe/Typ; Fehler-Notices (kaputt/fremd/ungültig, max. 5 Fehler).
    Globale CSS-Regeln `:focus-visible` und `.seg button:hover`.
  - Dateien: `songbridge/web/index.html`
  - AK: AK-1.1, AK-1.3, AK-1.6
  - Abhängig: T20 · nicht gleichzeitig mit T24 (gleiche Datei)

- [ ] **T22 UI: Import-Dialog**
  - Beschreibung: `<dialog>` laut design-spec 3.2 mit Häkchen je Bereich, Details alt → neu,
    Hinweis ältere/neuere Version und ignorierte Felder; vorher ausstehenden Autosave auslösen;
    nach Erfolg alle Karten + Formatierung neu laden; Pfad-Hinweise mit [Pfad leeren] und
    „Zu ProPresenter ▸“.
  - Dateien: `songbridge/web/index.html`
  - AK: AK-1.4, AK-1.5, AK-1.7, AK-1.8
  - Abhängig: T21

- [ ] **T23 UI: Letzte Sicherungen wiederherstellen**
  - Beschreibung: `details` „Letzte Sicherungen (n)“, leerer Zustand, „Wiederherstellen“ mit
    `armed`-Zweimal-Klick → Vorschau-Dialog aus T22.
  - Dateien: `songbridge/web/index.html`
  - AK: AK-1.5
  - Abhängig: T22

## Phase 3 – Titelfolie in der Oberfläche

- [ ] **T24 UI: Fieldset „Titelfolie“ erweitern**
  - Beschreibung: neue `STYLE_FORM`-Typen `font-inherit`, `color-inherit`, `seg3` (Liedtext/An/Aus,
    `role="radiogroup"`) für `title.font`, `title.color`, `title.bold`, `title.italic`,
    `title.uppercase`; Akzentpunkt bei eigenem Wert; Link „Titelfolie wieder wie Liedtext“;
    „Auf Beispiel zurücksetzen“ setzt `title` auf `null`; Vorschau-Kachel nutzt `titleStyle`;
    Zeilen deaktiviert, wenn `title_slide` aus.
  - Dateien: `songbridge/web/index.html`
  - AK: AK-2.3
  - Abhängig: T14 · ∥ T15–T20, T25, T27 (Backend) · nicht gleichzeitig mit T21–T23, T31, T32 (gleiche Datei)

## Phase 4 – US-2 MCP-Server

- [ ] **T25 Feldänderungen, Protokoll, Rückgängig (Backend-Logik)**
  - Beschreibung: `songbridge/change_log.py` (`append`, `read` tolerant, Rotation 1 MB);
    `settings_store.apply_field_changes(changes, source, summary)` (alle validieren → schreiben →
    protokollieren) und `undo(change_id, force)` mit Konfliktprüfung. Tests: ungültig → nichts
    gespeichert; mehrere Felder = ein Eintrag; Undo, Undo eines Undo, Konflikt, kaputte Logzeile.
  - Dateien: `songbridge/change_log.py`, `songbridge/settings_store.py`, `tests/test_change_log.py`
  - AK: AK-2.4
  - Abhängig: T16 · ∥ T18, T19, T24, T27

- [ ] **T26 Endpunkte für Claude und Port-Datei**
  - Beschreibung: `PATCH /api/settings/fields`, `GET /api/changes`, `POST /api/changes/<id>/undo`,
    `GET /api/mcp/info` (echter Programmpfad, Snippets, `lastSeen`); `runtime.json` in `main()`
    schreiben/löschen; `lastSeen` aus Header `X-SongBridge-Client`.
  - Dateien: `songbridge/app.py`, `tests/test_api_changes.py`
  - AK: AK-2.1, AK-2.4, AK-2.7
  - Abhängig: T25, T20 (gleiche Datei `app.py`)

- [ ] **T27 MCP-Protokollkern**
  - Beschreibung: `songbridge/mcp/protocol.py`: `handle(message) -> dict | None` für `initialize`
    (Versionsaushandlung), `notifications/initialized`, `ping`, `tools/list`, `tools/call`;
    Fehlercodes; `serve(stdin, stdout, registry)` zeilenweise. Tests mit aufgezeichneten
    Nachrichtenfolgen, ungültigem JSON, unbekannter Methode.
  - Dateien: `songbridge/mcp/__init__.py`, `songbridge/mcp/protocol.py`, `tests/test_mcp_protocol.py`
  - AK: AK-2.1
  - Abhängig: T01 · ∥ alle Pakete ab T02 (neue Dateien)

- [ ] **T28 MCP-Client und Fehlertexte**
  - Beschreibung: `songbridge/mcp/client.py`: URL aus `SONGBRIDGE_URL` → `runtime.json` → 5005,
    Identitäts-/`apiVersion`-Prüfung, Abbildung auf die deutschen Texte (nicht gestartet, startet/
    Update, neu starten, Fehlertext der API). Tests gegen Flask-Testserver in einem Thread und
    gegen geschlossenen Port.
  - Dateien: `songbridge/mcp/client.py`, `tests/test_mcp_client.py`
  - AK: AK-2.6
  - Abhängig: T27, T26

- [ ] **T29 MCP-Werkzeuge**
  - Beschreibung: `songbridge/mcp/tools.py` mit den 10 Werkzeugen aus architecture.md 7.4
    (Beschreibung, `inputSchema`, Handler, Antworttexte „vorher → nachher“ + Änderungsnummer).
    Tests: kein Werkzeug mit „delete“/„remove“/„write_library“; `get_settings` zeigt nur
    `passwordSaved`; Import zweistufig; Liedsuche mit Vorschlägen; Export-Datei landet im Zielordner.
  - Dateien: `songbridge/mcp/tools.py`, `tests/test_mcp_tools.py`
  - AK: AK-2.2, AK-2.4, AK-2.5
  - Abhängig: T28

- [ ] **T30 Start mit `--mcp`, Bundle, Ende-zu-Ende-Test**
  - Beschreibung: `songbridge/mcp/server.py` (`run()`, stdout-Schutz, Log); Weiche in
    `packaging/main.py` und `songbridge/__main__.py`; `SongBridge.spec` `hiddenimports` für
    `songbridge.mcp.*`; Test (`slow`): echte SongBridge im Thread, `python -m songbridge --mcp`
    als Subprozess, `update_settings format.title.bold=true` → nächster Export hat fetten Titel;
    Werkzeugaufruf bei gestoppter SongBridge → Meldung statt Absturz. CI: `--mcp`-Smoke-Schritt.
    Optional: Konformitätstest mit `mcp`-SDK-Client (nur `requirements-dev.txt`, E3).
  - Dateien: `songbridge/mcp/server.py`, `songbridge/__main__.py`, `packaging/main.py`,
    `packaging/SongBridge.spec`, `.github/workflows/build.yml`, `tests/test_mcp_e2e.py`
  - AK: AK-2.1, AK-2.3, AK-2.6
  - Abhängig: T29, T10

- [ ] **T31 UI: Karte „Claude (MCP)“**
  - Beschreibung: Karte am Ende (nach „Sicherung“); Status-Badge mit Text; `details` „Einrichten“
    mit `.snippet` aus `GET /api/mcp/info` + Kopieren (Fallback: Text markieren); Liste der letzten
    Änderungen (5, „Alle anzeigen“ bis 50), Rückgängig: ein Klick, bei Konflikt `armed`; leerer
    Zustand; Neuladen beim Öffnen des Reiters.
  - Dateien: `songbridge/web/index.html`
  - AK: AK-2.1, AK-2.4, AK-2.7
  - Abhängig: T26, T23 (gleiche Datei)

- [ ] **T32 UI: Claude-Änderungen nicht überschreiben (W1)**
  - Beschreibung: `saveStyle` sendet `baseRev`; bei 409 Autosave pausieren und Notice „Claude hat
    die Formatierung geändert (…) [Neu laden]“; beim Fenster-Fokus `GET /api/changes?since=`;
    `#st-saved` „Zuletzt geändert über Claude, HH:MM“. Gleiches für Playlist-Einstellungen.
  - Dateien: `songbridge/web/index.html`
  - AK: AK-2.7
  - Abhängig: T31

## Phase 5 – Abschluss

- [ ] **T33 Anleitung ergänzen**
  - Beschreibung: Abschnitte „Einstellungen sichern und wiederherstellen“ und „Claude einbinden“
    (Claude Desktop, Claude Code, nur lokal, macOS-Hinweis nach Update) in `ANLEITUNG.md` und
    `GUIDE.md`; Entwickler-Befehle (ruff, mypy, pytest) als kurzer Abschnitt in `GUIDE.md`.
  - Dateien: `docs/ANLEITUNG.md`, `docs/GUIDE.md`
  - AK: AK-1.1, AK-2.1, AK-0.1
  - Abhängig: T30, T23

- ~~**T34 Kein Auto-Update am Sonntag (optional)**~~ — **gestrichen** (Joschua, 29.11.: keine Sonderregel für Sonntag)
  - Beschreibung: `general.no_sunday_update` in `app_settings.py`, Register, Bundle-Bereich
    `updates`; `_update_on_start` überspringt sonntags; Schalter in der Karte „Programm-Updates“.
    Tests mit festgelegtem Datum.
  - Dateien: `songbridge/app_settings.py`, `songbridge/app.py`, `songbridge/settings_schema.py`,
    `songbridge/config_bundle.py`, `songbridge/web/index.html`, `tests/test_update_sunday.py`
  - AK: AK-0.3 (Release-Sicherheit, ergänzend)
  - Abhängig: T20, T32 · Entscheidung E2

- [ ] **T35 Abnahme und manueller Test**
  - Beschreibung: Alle AK durchgehen (Tabelle unten abhaken); gebautes Programm aus der CI auf
    macOS und Windows: Export/Import zwischen zwei Datenordnern, Claude Desktop einbinden,
    „Mach die Titelfolie fett“ → Export prüfen in ProPresenter, Rückgängig, SongBridge beenden →
    Meldung; Windows-Konsolenfenster beim MCP-Start beobachten (Risiko in architecture.md 9).
  - Dateien: – (Ergebnis als Kommentar im PR)
  - AK: alle, insbesondere AK-0.4
  - Abhängig: T33

## Parallelisierung (Kurzfassung)

| Welle | Pakete parallel |
|---|---|
| 1 | T01 |
| 2 | T02 ∥ T04 ∥ T27 |
| 3 | T03 ∥ T05 ∥ T06 ∥ T07 ∥ T08 ∥ T09 (T03 nur Quellcode, T05–T09 nur `tests/`) |
| 4 | T10 ∥ T11 |
| 5 | T12 ∥ T13 (nach T11) |
| 6 | T14 ∥ T15 |
| 7 | T16 → T17 (beide `app.py`) ∥ T24 (`index.html`) |
| 8 | T18 ∥ T25 (neue Module) |
| 9 | Backend nacheinander (`app.py`): T19 → T20 → T26 · UI nacheinander (`index.html`): T21 → T22 → T23 → T31 → T32 |
| 10 | T28 → T29 → T30 → T33 → T35 |

Regel: Pakete, die dieselbe Datei ändern (`app.py`, `index.html`, `export.py`, `build.yml`), laufen
nie gleichzeitig, auch wenn ihre fachlichen Abhängigkeiten das erlauben würden.

## Abdeckung der Akzeptanzkriterien

| AK | Pakete |
|---|---|
| AK-0.1 | T01, T02, T03, T04, T33 |
| AK-0.2 | T04, T05, T06, T07, T08 |
| AK-0.3 | T10 |
| AK-0.4 | T05, T06, T07, T09, T11, T12, T14, T35 |
| AK-1.1 | T20, T21, T33 |
| AK-1.2 | T12, T18, T20 |
| AK-1.3 | T18, T20, T21 |
| AK-1.4 | T19, T20, T22 |
| AK-1.5 | T19, T20, T22, T23 |
| AK-1.6 | T11, T15, T18, T19, T20, T21 |
| AK-1.7 | T18, T22 |
| AK-1.8 | T19, T20, T22 |
| AK-2.1 | T17, T26, T27, T30, T31, T33 |
| AK-2.2 | T15, T16, T29 |
| AK-2.3 | T13, T14, T24, T30 |
| AK-2.4 | T15, T25, T26, T29, T31 |
| AK-2.5 | T17, T29 |
| AK-2.6 | T28, T30 |
| AK-2.7 | T16, T26, T31, T32 |
