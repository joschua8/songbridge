# SongBridge – Architektur (Phase 2)

Stand: 29.11.2026 · Grundlage: `docs/requirements.md`, `docs/ux-flows.md`, `docs/design-spec.md` und
der Code auf `claude/project-thread-b23yuf` · Status: **freigegeben von Joschua am 29.11.2026** (ohne Sonntag-Sonderregel)

Leitlinie: SongBridge läuft sonntags im Gottesdienst. Deshalb kommt **erst** ein Sicherheitsnetz
(Tests, Lint, Typecheck, CI-Gate), **dann** werden bestehende Module so wenig wie möglich verändert.
Neue Funktionen liegen in **neuen Modulen** mit reinen, testbaren Funktionen. `app.py` bekommt nur
dünne Endpunkte.

## 1. Ist-Stand (relevant für diese Runde)

| Baustein | Datei | Beobachtung |
|---|---|---|
| Flask-API + Start | `songbridge/app.py` | Pfade werden **beim Import** aus Umgebungsvariablen gelesen (`SONGS_DIR`, `APP_SETTINGS`, `PP_BACKUP_DIR`, `SONGBRIDGE_DATA`). `load_app_settings`/`save_app_settings`/`load_aliases` liegen hier. `main()` parst `--port`, `--no-browser`, `--after-update`. |
| Formatierung | `propresenter/export.py` | `ExportStyle`/`TextStyle` (Dataclasses), `from_dict` **tolerant** (klemmt/ersetzt still), `save_style` schreibt atomar (`.json.part` → `replace`). Titel: `title_slide`, `title_size`, `title_meta`, `meta_size`, `title_center`; Titelschrift = `replace(main, size=title_size)` in `build_rtf`. UUIDs per `uuid5` → Export ist deterministisch. |
| Playlist | `propresenter/playlist.py` | `PlaylistSettings` tolerant; `save_settings` **nicht atomar**. Pfade `show_root`, `song_library`, `macros_file`, `silence_dir`, `pp_api`. Playlist-UUIDs per `uuid4` (nicht deterministisch). |
| Passwort | `credentials.py` | Schlüsselbund, sonst `credentials.json` (0600). |
| App-Einstellungen | `app_settings.json` | `ct_url`, `ct_user`, `ct_token` (!), `auto_update`; nicht atomar geschrieben. |
| Updates | `updater.py` | Start-Update vor dem Server; macOS: beenden + Nutzer öffnet neu. |
| UI | `web/index.html` | eine Datei; `STYLE_FORM`-Tabelle; Autosave 500 ms nach Eingabe mit **ganzem** Stil (`PUT /api/export/settings`). |
| Build | `.github/workflows/build.yml`, `packaging/SongBridge.spec` | PyInstaller onefile, `console=True`; Release bei jedem Push auf `master`, nur Smoke-Test. |
| API-Schutz | – | Nur Bindung an `127.0.0.1`. Keine Prüfung von `Host`/`Origin`, kein Token. |

## 2. Zielbild und Ordnerstruktur

```
songbridge/
  app.py                 Endpunkte (dünn), main(): neu --mcp-Weiche nur in Einstiegspunkten
  fileio.py              NEU  atomic_write_json(), read_json_dict()
  app_settings.py        NEU  load/save_app_settings, load/save_aliases (aus app.py verschoben)
  settings_schema.py     NEU  Feldregister: Pfad, Typ, Grenzen, Enum, Label, Beschreibung; strikte Validierung
  settings_store.py      NEU  Lesen/Schreiben aller Bereiche, rev(), apply_field_changes(), undo()
  change_log.py          NEU  mcp_log.jsonl lesen/schreiben (tolerant)
  config_bundle.py       NEU  Sicherungsdatei: build / parse / validate / diff / apply / backups
  mcp/                   NEU  MCP-Server (nur Standardbibliothek + requests)
    __init__.py
    protocol.py          JSON-RPC 2.0 über stdio, MCP-Lebenszyklus
    client.py            HTTP-Client zur laufenden SongBridge, Port-Ermittlung, Fehlertexte
    tools.py             Werkzeug-Definitionen (inputSchema) + Handler
    server.py            run(): verbindet protocol + tools; Log nach stderr/Datei
  propresenter/export.py ERWEITERT  TitleStyle, effective_title_style()
  web/index.html         ERWEITERT  Titelfolie-Felder, Karten „Sicherung & Wiederherstellung“, „Claude (MCP)“
packaging/main.py        ERWEITERT  `--mcp` → songbridge.mcp.server.run() (vor Import von app)
songbridge/__main__.py   ERWEITERT  dito für `python -m songbridge --mcp`
pyproject.toml           NEU  pytest-, ruff-, mypy-Konfiguration
requirements-dev.txt     NEU  pytest, ruff, mypy, types-requests, types-protobuf
tests/
  conftest.py            Umgebung isolieren (vor jedem songbridge-Import), Fixtures
  fixtures/sng/ …        Beispiel-Lieder (einsprachig, zweisprachig, Umlaute, cp1252, BOM)
  fixtures/freetext/ …   Freitext-Beispiele
  fixtures/settings/ …   alte/kaputte/fremde Einstellungsdateien, Sicherungen v1
  fixtures/ct/ …         nachgebaute ChurchTools-Antworten (Ablaufplan)
  fixtures/golden/ …     heutige .pro-Ausgaben (Golden Master)
  tools/make_golden.py   erzeugt fixtures/golden aus dem aktuellen Code (nur bewusst ausführen)
  test_*.py
```

Abhängigkeitsrichtung (keine Zyklen): `fileio` ← `app_settings`, `export`, `playlist` ←
`settings_schema` ← `settings_store` ← `change_log`/`config_bundle` ← `app`. `mcp/*` importiert
**nichts** aus `app` und keine Flask-Teile – es spricht nur HTTP.

## 3. US-0 Qualitäts-Grundlage

### 3.1 Werkzeuge (`pyproject.toml`)

- **pytest**: `testpaths = ["tests"]`, `addopts = "-q --strict-markers"`, Marker `slow`
  (Subprozess-/Integrationstests). Befehl: `python -m pytest`.
- **ruff** (Befehl `ruff check .`): `target-version = "py312"`, `line-length = 120`,
  `select = ["E", "F", "W", "I", "B", "UP"]`, `ignore = ["E501", "E731"]` (heute 44 Zeilen > 120;
  Lambdas als Hilfsfunktionen sind Stil des Codes), `extend-exclude = ["songbridge/propresenter/proto"]`.
  Kein `ruff format` in dieser Runde (riesiger Diff ohne Nutzen).
- **mypy** (Befehl `mypy`): `files = ["songbridge", "tests"]`, `python_version = "3.12"`,
  Standard **nicht strikt** für Bestandscode (`check_untyped_defs = false`), `warn_unused_ignores = true`.
  - `exclude = ["songbridge/propresenter/proto/"]` und Override für die ohne Paket importierten
    `*_pb2`-Module (`graphicsData_pb2`, `hotKey_pb2`, `propresenter_pb2`, `basicTypes_pb2`, …):
    `ignore_missing_imports = true`, `follow_imports = "skip"`.
  - `pymupdf`/`fitz`, `keyring`: `ignore_missing_imports = true`.
  - **Strikt** (`disallow_untyped_defs`, `disallow_any_generics`, `warn_return_any`) per Override für
    alle neuen Module: `songbridge.fileio`, `app_settings`, `settings_schema`, `settings_store`,
    `change_log`, `config_bundle`, `songbridge.mcp.*`.
  - Funde im Bestand werden minimal behoben; wo das Verhalten ändern könnte: gezieltes
    `# type: ignore[code]  # Grund`.

### 3.2 Testaufbau

- **Isolierung:** Da Pfade beim Import feststehen, setzt `tests/conftest.py` *vor* jedem
  `songbridge`-Import `SONGBRIDGE_DATA`, `SONGS_DIR`, `EXPORT_SETTINGS`, `PLAYLIST_SETTINGS`,
  `APP_SETTINGS`, `PP_BACKUP_DIR`, `SONGBRIDGE_CREDENTIALS`, `SONGBRIDGE_NO_UPDATE=1`, `PP_SHOW_ROOT`
  auf ein Sitzungs-Temp-Verzeichnis. Fixture `data_dir` (function scope) patcht zusätzlich alle
  Pfad-Konstanten (`export.SETTINGS_PATH`, `playlist.SETTINGS_PATH`, `app.APP_SETTINGS_PATH`,
  `app.ALIASES_PATH`, `app.SONGS_DIR`, `app.BACKUP_DIR`, `app.ORIGINALS_DIR`, `credentials.FILE_PATH`)
  per `monkeypatch` auf `tmp_path` – zentrale Liste in `tests/conftest.py::PATH_ATTRS`.
- Fixture `client` = `app.app.test_client()`; `keyring` wird per Fixture durch ein Speicher-Backend
  ersetzt (nie der echte Schlüsselbund).
- **Golden Master (AK-0.4):** `tests/tools/make_golden.py` erzeugt einmalig **vor** jeder
  Feature-Änderung `.pro` + `.json` für jede Fixture-Datei mit Standardstil und 2–3 Stilvarianten.
  `test_export_golden.py` vergleicht **byte-genau** (Export ist deterministisch). Playlist:
  Vergleich nach Normalisierung der `uuid4`-Felder (Protobuf parsen, UUIDs durch Zähler ersetzen).
  Golden-Dateien werden nur mit Begründung im Commit neu erzeugt.

### 3.3 CI-Gate (AK-0.3)

`build.yml`: neuer Job `checks` (ubuntu, Python 3.12): `pip install -r requirements.txt -r
requirements-dev.txt`, `ruff check .`, `mypy`, `pytest`. `build` bekommt `needs: [version, checks]`
und führt **vor** PyInstaller `pytest -m "not slow"` auch auf macOS/Windows aus (Pfad-/Encoding-Fehler
zeigen sich nur dort). `release` hängt weiter an `build` → ohne grüne Prüfungen kein Release.
Zusätzlicher Smoke-Schritt: `printf '<initialize>\n<tools/list>\n' | ./dist/SongBridge* --mcp`
muss eine gültige Antwort mit `songbridge_get_settings` liefern.

## 4. Gemeinsame Grundlage für US-1 und US-2

### 4.1 Atomisches Schreiben (`fileio.py`)

`atomic_write_json(path, data, *, mode=None, indent=2, sort_keys=False)`: schreibt `path.tmp-<pid>`,
`flush` + `os.fsync`, `os.replace`. `mode=0o600` für `app_settings.json`. Alle vier
Einstellungsdateien nutzen danach diese Funktion. **Inhalt und Formatierung der Dateien bleiben
gleich** (gleiche `indent`/`sort_keys` wie heute: export/playlist/app `indent=2`, aliases `indent=1,
sort_keys=True`) – durch Tests aus T08 abgesichert.

### 4.2 Feldregister (`settings_schema.py`)

Eine Tabelle beschreibt jedes einstellbare Feld; sie ist die **einzige Quelle** für strikte
Validierung (MCP, Import), den Schema-Endpunkt und die Feldbeschreibungen für Claude.

```python
@dataclass(frozen=True)
class Field:
    path: str            # "format.title.bold", "format.main.size", "playlist.include_items", "general.auto_update"
    kind: Literal["bool", "int", "float", "str", "color", "enum", "font", "path", "list", "macro_rules", "hotkeys"]
    label: str           # deutsch, wie in der UI („Titelfolie: Fett“)
    description: str     # ein Satz für Claude
    nullable: bool = False   # True = „wie Liedtext“ erlaubt (null)
    minimum: float | None = None; maximum: float | None = None
    choices: tuple[str, ...] = ()
    mcp_writable: bool = True
```

Namensräume: `format.*` = `ExportStyle` (gespeichert in `export_settings.json`, Pfad ohne Präfix),
`playlist.*` = `PlaylistSettings`, `general.*` = `ct_url`, `ct_user`, `auto_update`.
Funktionen: `FIELDS`, `get_field(path)`, `validate(path, value) -> FieldError | None` (**strikt**:
kein Klemmen; Fehlertext mit erlaubtem Bereich, z. B. „Titelgröße muss zwischen 8 und 300 pt
liegen.“), `describe(values, fonts) -> list[dict]`. Schriften: erlaubt sind die Namen aus
`export.FONTS` (= `font_choices()`); Fehler „Schrift ‚X‘ ist nicht verfügbar.“
Nicht im Register (also weder lesbar noch schreibbar über das Register): `ct_token`, Passwörter.
`general.ct_url`/`ct_user` sind lesbar, aber `mcp_writable=False`.
Ein Test stellt sicher, dass **jedes** Dataclass-Feld von `ExportStyle`/`TextStyle`/`TitleStyle`/
`PlaylistSettings` einen Eintrag hat (kein Auseinanderlaufen).

### 4.3 Revision gegen verlorene Änderungen (löst W1)

`settings_store.rev(section) -> str` = erste 12 Zeichen von SHA-256 der Datei (oder `"0"`, wenn sie
fehlt). `GET /api/export/settings` und `GET /api/playlist/library` liefern zusätzlich `rev`.
`PUT /api/export/settings` und `PUT /api/playlist/settings` akzeptieren optional `baseRev`
(Feld im Body bzw. Header `If-Match`); passt es nicht, **409** mit
`{"error": …, "rev": …, "style": <aktueller Stand>, "changedBy": "mcp"|"import"|"" }`.
Ohne `baseRev` verhält sich der Endpunkt wie heute (Rückwärtskompatibilität, Tests).
Die UI schickt `baseRev` mit; bei 409 pausiert der Autosave und zeigt „Claude hat die Formatierung
geändert … [Neu laden]“ (ux-flows 3.3). Damit ist W1 serverseitig gelöst, nicht nur über
Fenster-Fokus. Zusätzlich prüft die UI beim Fokussieren des Fensters `GET /api/changes?since=<ts>`,
um den Hinweis schon vor der nächsten Eingabe zu zeigen.

### 4.4 Schutz der lokalen API

**Risiko:** Jeder lokale Prozess und – über DNS-Rebinding oder Formular-POSTs (CSRF) – jede
Webseite im Browser kann `127.0.0.1:5005` ansprechen. Formular-POSTs erreichen heute z. B.
`POST /api/update/install` oder `/api/ct/logout`; per DNS-Rebinding wäre alles lesbar/änderbar.
**Maßnahme (T17):** `@app.before_request`:
1. `Host` muss `127.0.0.1:<port>` oder `localhost:<port>` sein, sonst 403 (stoppt DNS-Rebinding).
2. Bei nicht-GET/HEAD: ist ein `Origin`-Header gesetzt, muss er `http://127.0.0.1:<port>` bzw.
   `http://localhost:<port>` sein, sonst 403 (stoppt CSRF; die UI sendet ihren eigenen Origin,
   der MCP-Client keinen).

**Kein Token in dieser Runde:** Ein Token in einer Datei schützt nicht vor lokalen Prozessen desselben
Benutzers (die könnten die Datei lesen) und bringt Komplexität in UI und MCP. Gegen das reale
Restrisiko (Schadsoftware des Benutzers) hilft er nicht. → Entscheidung E6.

## 5. Titelfolie formatieren (AK-2.3, löst W4)

### 5.1 Datenmodell

```python
@dataclass
class TitleStyle:            # None = „wie Liedtext“ (erben)
    font: str | None = None
    color: str | None = None     # "#rrggbb"
    bold: bool | None = None
    italic: bool | None = None
    uppercase: bool | None = None

class ExportStyle:
    ...
    title_size: float = 130      # bleibt flach (bestehende Dateien!)
    title: TitleStyle = field(default_factory=TitleStyle)
```

- Gespeichert: `"title": {"font": null, "color": null, "bold": null, "italic": null, "uppercase": null}`.
- **Laden alter Dateien:** `title` fehlt → alles `None` → Export identisch. `from_dict` bekommt
  `_title_style(data)`: `null`/fehlend → `None`; ungültige Werte → `None` (tolerant wie bisher).
- **Benennung (W4):** Speicherschlüssel bleiben `title_size` (flach) und `title.*` (verschachtelt);
  das Feldregister bildet sie als `format.title_size` und `format.title.bold` ab. Kein Umbenennen
  von `title_size` (würde alle bestehenden `export_settings.json` brechen; Alias-Logik wäre Magie).
- `effective_title_style(style) -> TextStyle` = `replace(style.main, size=style.title_size,
  **{k: v for k, v in asdict(style.title).items() if v is not None})`.

### 5.2 Export

`build_rtf` nutzt `effective_title_style()` statt `replace(m, size=…)`. Schrift-/Farbtabelle:
- Weicht die Titelschrift von `main` ab (Familie oder Schnitt), kommt **nur dann** ein Eintrag
  `\f4` hinzu und der Titel nutzt `\f4`; sonst bleibt `\f0` (heutiger Schnitt bei `bold=None`).
  Achtung: Heute ist `\f0` = `main.postscript()` inkl. fett/kursiv. Titel `bold=False` bei fettem
  Liedtext braucht deshalb einen eigenen Eintrag.
- Weicht die Titelfarbe ab, kommt **nur dann** eine Farbe in `colortbl` hinzu.
- Regressionstest: Golden-Master mit unveränderten Einstellungen **byte-gleich**; neue Tests prüfen
  `\b`/`\i`, Fonttabelle und Farbe auf der Titelfolie und dass die Liedtext-Folien unverändert sind.
- `preview()` liefert zusätzlich `titleStyle` (effektiv), damit UI und MCP-Vorschau dieselbe Wahrheit
  zeigen.

### 5.3 UI (Entscheidung zwischen ux-flows 3.4 und design-spec 4)

Umgesetzt wird **design-spec 4**: Fett / Kursiv / Großbuchstaben je als `.seg` mit drei Optionen
„Liedtext | An | Aus“ (`role="radiogroup"`), Schriftart als `<select>` mit erster Option
„Wie Liedtext (Helvetica)“, Farbe als `.inherit-color`, Akzentpunkt für eigene Werte, Link
„Titelfolie wieder wie Liedtext“. Begründung: Ein Drei-Zustands-Knopf (ux-flows: gedämpft = geerbt)
ist im dunklen Technikraum schwer zu unterscheiden und nicht eindeutig per Screenreader; `.seg` ist
vorhanden und zeigt den Zustand in Text. AA (Großbuchstaben) aus ux-flows wird übernommen, weil
`TextStyle.uppercase` existiert und es dieselbe Zeilenart ist.

## 6. US-1 Konfigurationsdatei (`config_bundle.py`)

### 6.1 Format (Version 1)

```json
{
  "kind": "songbridge-settings",
  "format_version": 1,
  "app_version": "2026.11.29.57",
  "created": "2026-11-29T10:32:00+01:00",
  "sections": {
    "format":      { …ExportStyle.to_dict() … },
    "playlist":    { …PlaylistSettings.to_dict() ohne Pfadfelder … },
    "paths":       { "show_root": "", "song_library": "", "macros_file": "", "silence_dir": "", "pp_api": "" },
    "churchtools": { "ct_url": "https://…", "ct_user": "…" },
    "updates":     { "auto_update": true },
    "aliases":     { "<gelöschte Präsentation>": "<behaltene>" }
  }
}
```

- `paths` ist ein eigener Bereich, damit man beim Rechnerwechsel die Pfade weglassen kann
  (ux-flows 2.3) – technisch Teil von `playlist_settings.json`.
- **Nie enthalten** (AK-1.3): `ct_token`, Passwörter, `credentials.json`. `build_bundle` nimmt die
  Felder explizit auf (Allowlist, keine Blacklist). Beim Import werden Schlüssel `ct_token`,
  `password`, `token` in jedem Bereich verworfen und als Hinweis gemeldet.
- Dateiname: `SongBridge-Einstellungen-JJJJ-MM-TT.json` (AK-1.1), UTF-8, `indent=2`.

### 6.2 Reine Funktionen

| Funktion | Aufgabe |
|---|---|
| `read_state() -> State` | liest alle Bereiche über `settings_store` |
| `build_bundle(state, app_version, now) -> dict` | Allowlist, s. o. |
| `parse_bundle(raw: bytes) -> ParsedBundle` | > 5 MB / kein JSON / kein Objekt / `kind` fehlt → `BundleError(code, message)` mit Texten aus ux-flows 2.5; `migrate()` über Tabelle `MIGRATIONS: dict[int, Callable]` (heute leer); `format_version` > aktuell → Hinweis „neuere SongBridge“, Import erlaubt |
| `validate_bundle(parsed) -> list[FieldError]` | jedes **vorhandene** bekannte Feld strikt über `settings_schema.validate`; unbekannte Felder → `ignored` (Anzahl); fehlende → Standardwert (AK-1.7) |
| `diff(current, incoming) -> list[SectionDiff]` | je Bereich `same`/`changed`/`missing` + Feldliste `(label, alt, neu)` |
| `apply(incoming, sections, reason) -> ApplyResult` | s. 6.3 |
| `path_warnings(state) -> list[PathWarning]` | Pfade, die hier nicht existieren (AK-1.8) |
| `list_backups()`, `load_backup(name)` | `backup/einstellungen/` |

### 6.3 Anwenden – alles oder nichts (AK-1.5, AK-1.6)

1. Validieren (bei Fehlern Abbruch, nichts geschrieben).
2. Aktuellen Stand als Bundle nach `backup/einstellungen/JJJJ-MM-TT_HHMMSS_<grund>.json` schreiben
   (`grund` ∈ `vor-import`, `vor-wiederherstellung`). Schlägt das fehl → Abbruch.
   **Eine Datei im Exportformat** statt Ordnerkopie (ux-flows: Ordner, design-spec: Datei):
   Wiederherstellen ist dann einfach ein Import derselben Datei; behalten werden die letzten 30.
3. Alle Zieldateien als Temp-Dateien schreiben (`fileio`), dann nacheinander `os.replace`.
4. Fehler in Schritt 3 → die bereits ersetzten Dateien aus dem Backup von Schritt 2 zurückschreiben,
   Fehler melden („Es gilt weiter der vorherige Stand.“).
5. Danach: `ct.clear()` wenn sich `ct_url`/`ct_user` geändert haben (Login gehört zum alten Konto;
   der gespeicherte Token bleibt unangetastet, wie bei `PUT /api/settings`), `path_warnings` liefern.

`ct_token` in `app_settings.json` wird beim Schreiben des Bereichs `churchtools` **beibehalten**.

### 6.4 Pfade, die es nicht gibt (löst W2)

Der Import übernimmt Pfade **ohne** Existenzprüfung (anders als `PUT /api/playlist/settings`), weil
AK-1.8 das verlangt. Heute fällt `PlaylistSettings.song_dir()/root()` bei einem gesetzten, aber
fehlenden Pfad **nicht** auf die Automatik zurück. Diese Laufzeitlogik wird in dieser Runde **nicht**
geändert (Sonntagsrisiko). Stattdessen: Hinweis je Pfad mit Knopf **[Pfad leeren]** (setzt das Feld
auf „automatisch“ über den bestehenden Endpunkt). → Entscheidung E4.

### 6.5 Endpunkte

| Methode + Pfad | Body / Antwort |
|---|---|
| `GET /api/config-bundle/export` | Datei-Download (`Content-Disposition` mit Dateiname) + Header `X-Bundle-Summary` (Zahlen für den Erfolgstext) |
| `POST /api/config-bundle/preview` | Rohdaten der Datei (`application/json`, max. 5 MB) → `{meta, sections: [SectionDiff], warnings, ignored, currentRev}` oder 400 mit `{error, details[≤5], more}` – **schreibt nichts** |
| `POST /api/config-bundle/apply` | `{bundle, sections: [...], currentRev}` → 409, wenn sich der Stand seit der Vorschau geändert hat; sonst `{backup, pathWarnings}` |
| `GET /api/config-bundle/backups` | letzte 10: `{name, created, reason}` |
| `POST /api/config-bundle/backups/<name>/preview` | wie Vorschau, Quelle = Sicherung (W6) |

Zustandslos: `apply` bekommt die Datei erneut; `currentRev` (Hash über alle Bereiche) schützt
davor, dass zwischen Vorschau und Übernehmen etwas anderes geändert wurde. Das deckt die
zweistufige Bestätigung im Chat ab (W3), ohne Server-Sitzungen.

### 6.6 UI (Entscheidung zwischen ux-flows 2 und design-spec 3)

- **Platzierung: design-spec** – Karten „Sicherung & Wiederherstellung“ und „Claude (MCP)“ **am
  Ende** des Einstellungs-Grids, nach „Liederdatenbank“. Die gewohnte Reihenfolge der
  Sonntagskarten bleibt unverändert.
- **Vorschau: design-spec-Dialog** (`<dialog>` + `showModal()`), Anfangsfokus „Abbrechen“, **mit**
  Häkchen je Bereich aus ux-flows (das Backend kann Teilimporte, Standard: alle an); der Import der
  angehakten Bereiche bleibt alles-oder-nichts.
- **Letzte Sicherungen** (ux-flows 2.4, löst W6): `details` in derselben Karte, Wiederherstellen mit
  `armed`-Zweimal-Klick; läuft als Vorschau + Dialog wie ein Import.

## 7. US-2 MCP-Server

### 7.1 Entscheidung: eigene Minimal-Implementierung statt `mcp`-SDK

| | offizielles `mcp`-SDK | eigene Implementierung (`songbridge/mcp/protocol.py`) |
|---|---|---|
| Abhängigkeiten im Bundle | pydantic (+ Rust-Erweiterung), anyio, httpx, starlette, uvicorn, sse-starlette, jsonschema (+ rpds-py), … – geschätzt +15–25 MB, eigene PyInstaller-Hooks nötig | keine neuen (stdlib `json`, `sys`; `requests` ist schon da) |
| Umfang | vollständig (Resources, Prompts, HTTP) | nur, was wir brauchen: `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call` – ca. 200 Zeilen |
| Risiko | Versionssprünge des SDK, Bundle-Bruch wie bei pymupdf | Protokolländerungen: Versionen aushandeln, Konformitätstest |
| Testbarkeit | gut | sehr gut: `handle(message: dict) -> dict | None` ist rein |

**Empfehlung: eigene Implementierung.** Das SDK kommt optional als **Dev-Abhängigkeit** für einen
Konformitätstest (echter SDK-Client gegen unseren Server), nicht ins Programm. → E3.

Protokoll: zeilenweises JSON-RPC 2.0 über stdin/stdout (UTF-8). Unterstützte Versionen
`("2025-06-18", "2025-03-26", "2024-11-05")`; die des Clients wird gespiegelt, sonst die neueste.
`capabilities = {"tools": {"listChanged": false}}`, `serverInfo = {"name": "songbridge", "version": VERSION}`.
Werkzeugfehler kommen als Ergebnis mit `isError: true` und deutschem Text (Claude kann ihn
weitergeben), Protokollfehler als JSON-RPC-Fehler (`-32601`, `-32602`, `-32700`).
**stdout gehört allein dem Protokoll:** `sys.stdout` wird beim Start umgebogen; jede andere Ausgabe
geht nach stderr und `DATA_DIR/mcp_server.log`.

### 7.2 Start: `SongBridge --mcp`

- `packaging/main.py` und `songbridge/__main__.py` prüfen **vor** `from songbridge.app import main`,
  ob `--mcp` in `sys.argv` steht, und starten dann `songbridge.mcp.server.run()`. So wird weder
  Flask importiert noch der Port belegt noch der Updater ausgeführt.
- Konfigurationseintrag (vom Server mit echtem Pfad erzeugt, `GET /api/mcp/info`):
  gepackt `{"command": sys.executable, "args": ["--mcp"]}`, aus dem Quellcode
  `{"command": "<venv>/bin/python", "args": ["-m", "songbridge", "--mcp"]}`.
  Claude Code: `claude mcp add songbridge -- "<Pfad>" --mcp`.
- Die design-spec zeigt einen separaten `sb-mcp`-Pfad; das entfällt – **ein** Programm, ein Pfad.

### 7.3 Port-Ermittlung und Fehlerfälle (AK-2.6)

- SongBridge schreibt nach dem Binden in `main()` `DATA_DIR/runtime.json`
  `{port, pid, version, apiVersion, started}` (atomar), löscht sie bei normalem Ende (`atexit`).
- `mcp/client.py`: Reihenfolge `SONGBRIDGE_URL` (Tests) → `runtime.json` → `http://127.0.0.1:5005`.
  Jede Anfrage: Timeout 10 s, Header `X-SongBridge-Client: mcp/<version>`.
- Fehlerabbildung: Verbindung abgelehnt → „SongBridge ist nicht gestartet. Bitte SongBridge öffnen
  und es dann erneut versuchen.“; `runtime.json` < 90 s alt oder `/api/update` meldet `installing`
  → „SongBridge startet gerade (oder installiert ein Update) …“; `apiVersion` unbekannt →
  „SongBridge wurde aktualisiert – bitte Claude neu starten.“; HTTP 4xx → Text aus `error`.
  Nie ein Python-Traceback in der Antwort.
- `GET /api/config` bekommt `app: "SongBridge"` und `apiVersion: 1` (Identität + Versionsabgleich).

### 7.4 Werkzeuge

Alle Namen mit Präfix `songbridge_`. Keine Werkzeuge zum Löschen, keine Schreibzugriffe auf die
ProPresenter-Bibliothek, kein Live-Steuern (AK-2.5).

| Werkzeug | Eingabe (JSON Schema, gekürzt) | Ruft auf |
|---|---|---|
| `get_settings` | `{section?: "format"\|"playlist"\|"general"}` | `GET /api/settings/schema` → Werte + Felder (Label, Beschreibung, Typ, Grenzen, Auswahl, `inherited` = effektiver Wert bei `null`), `passwordSaved: bool` |
| `update_settings` | `{changes: [{path: string, value: any}] (1–20), summary?: string}` | `PATCH /api/settings/fields` – **eine** Änderung mit Nummer, `before → after` |
| `list_changes` | `{limit?: 1–50}` | `GET /api/changes` |
| `undo_change` | `{change_id?: string, force?: boolean}` | `POST /api/changes/<id>/undo` (ohne ID: letzte nicht rückgängig gemachte) |
| `search_songs` | `{query: string, limit?: 1–50}` | `GET /api/songs`; Suche wie Bibliothek (casefold in Titel/Autor), ohne Treffer `difflib`-Vorschläge |
| `get_song` | `{song_id: string}` | `GET /api/songs/<id>` |
| `preview_song` | `{song_id?: string, title?: string, only_title_slide?: boolean}` | `POST /api/export/preview` → Text: Folien + effektive Titel-/Liedtextformatierung; ohne `song_id` Beispieltitel |
| `export_config` | `{}` | `GET /api/config-bundle/export` → Datei in `~/Downloads` (sonst `DATA_DIR/exports`), Pfad zurück |
| `import_config_preview` | `{file_path: string}` | liest lokale `.json` (≤ 5 MB) → `POST /api/config-bundle/preview` |
| `import_config_apply` | `{file_path: string, sections?: string[], current_rev: string}` | `POST /api/config-bundle/apply` – Beschreibung verlangt ausdrücklich vorherige Bestätigung durch den Nutzer (W3) |

### 7.5 Änderungen, Protokoll und Rückgängig (AK-2.4, AK-2.7)

`PATCH /api/settings/fields` (`settings_store.apply_field_changes`):
1. Jede `path` muss im Register stehen und `mcp_writable` sein; jeder Wert wird strikt validiert;
   Pfad-Felder zusätzlich mit derselben Existenzprüfung wie `PUT /api/playlist/settings`.
   **Ein** Fehler → 400 mit allen Fehlern, nichts gespeichert.
2. Betroffene Dateien atomar schreiben (`fileio`).
3. Eintrag an `DATA_DIR/mcp_log.jsonl` anhängen (Zeile = JSON, `fsync`):

```json
{"id": "c-20261129-104101-3f2a", "ts": "2026-11-29T10:41:01+01:00", "source": "mcp",
 "summary": "Titelfolie: Fett Liedtext → An", "changes": [{"path": "format.title.bold", "before": null, "after": true}],
 "undo_of": null}
```

- „Vorheriger Stand gesichert“ = die `before`-Werte im Protokoll (kein Voll-Backup je Klick).
- `undo(id, force)`: prüft je Pfad `aktuell == after`; sonst 409 „Seitdem erneut geändert“, außer
  `force=true`. Schreibt `before` zurück und protokolliert einen neuen Eintrag mit `undo_of = id`
  (Rückgängig ist selbst rückgängig machbar). „Rückgängig gemacht“ wird beim Lesen abgeleitet.
- `change_log.read()` überspringt kaputte Zeilen und meldet `corrupt: true`; fehlende Datei = leer.
  Ab 1 MB wird nach `mcp_log.1.jsonl` rotiert.
- Konflikt-UI (ux-flows 3.5 vs. design-spec 5.2): **ohne Konflikt ein Klick** (umkehrbar),
  **bei Konflikt `armed`-Zweimal-Klick** mit Text „Seitdem erneut geändert – trotzdem? Nochmal klicken“.
- „Zuletzt verwendet“: Server merkt sich `X-SongBridge-Client`-Anfragen im Speicher; nach Neustart
  gilt der Zeitpunkt des letzten Protokolleintrags.

Weitere Endpunkte: `GET /api/settings/schema`, `GET /api/changes?limit=&since=`,
`POST /api/changes/<id>/undo`, `GET /api/mcp/info` (`command`, `args`, `snippetDesktop`,
`snippetCode`, `lastSeen`, `changeCount`).

## 8. Release-Sicherheit

1. **CI-Gate** (T10, gehört zu AK-0.3): kein Build/Release ohne grüne Prüfungen.
2. **Kein Auto-Update am Sonntag** (T34, optional): neues Feld `general.no_sunday_update`
   (`app_settings.json`, Standard siehe E2). `_update_on_start` überspringt die Installation, wenn
   lokal Sonntag ist; der Banner „Update verfügbar“ bleibt, Installation per Knopf weiter möglich.
   Teil der Sicherungsdatei (Bereich `updates`).
3. Arbeit auf Feature-Branches, Merge auf `master` nur nach Joschuas OK (Annahme A1, kein Code).

Beides ändert den Release-Prozess → **braucht Joschuas OK**.

## 9. Risiken

| Risiko | Auswirkung | Gegenmaßnahme |
|---|---|---|
| Refactoring für Lint/Typen ändert Verhalten | Fehler am Sonntag | Charakterisierungstests (T05–T09) **vor** Lint-/Typ-Fixes, die Code anfassen; nur sichere Autofixes |
| Golden Master enthält plattformabhängige Teile | rote Tests auf Windows/macOS | Fonts/`embed_songs` explizit im Test-Stil setzen; Vergleich in CI auf allen drei Systemen |
| Titel-Export ändert sich unbemerkt | alle Lieder anders formatiert | byte-genauer Golden-Test bei `title.* = null` |
| Autosave überschreibt Claude (W1) | Änderung „verschwindet“ | `rev`/409 + Hinweis in der UI |
| Mehrdatei-Import nicht wirklich atomar | halber Stand | Backup vor Schreiben + Rücksichern bei Fehler; Test mit simuliertem Fehler beim 2. `os.replace` |
| Windows: Claude startet `SongBridge.exe --mcp` mit sichtbarem Konsolenfenster (`console=True`) | irritiert | manueller Test (T35); falls störend: zweites EXE-Ziel `console=False` in der spec (Folgeaufgabe) |
| macOS: nach Update startet Claude die neue, noch nicht vom Nutzer geöffnete Datei → Gatekeeper beendet sie | MCP „nicht gestartet“ | Nutzer öffnet nach Update ohnehin neu (`REOPEN_HINT`); in ANLEITUNG erwähnen |
| Alte MCP-Prozesse nach Update (Claude hält sie offen) | API passt nicht | `apiVersion`-Abgleich mit klarer Meldung |
| PyInstaller-onefile startet langsam (Entpacken) | erster Werkzeugaufruf 1–3 s | akzeptabel; Server importiert kein Flask |
| Pfade aus anderem Rechner schalten Automatik ab (W2) | Lieder nicht gefunden | Hinweis + [Pfad leeren]; E4 |
| API ohne Schutz gegen Webseiten | Fremdzugriff | Host/Origin-Prüfung (T17) |
| Erwartung „Claude im Projekt (Cloud) greift zu“ (W5) | Enttäuschung | klar dokumentieren; E1 |

## 10. Entscheidungen für den Checkpoint

| # | Frage | Empfehlung |
|---|---|---|
| E1 | MCP nur lokal (stdio, Claude Desktop/Code auf dem SongBridge-Rechner)? Der Projekt-Claude in der Cloud kann ihn **nicht** nutzen (W5). | **Ja, nur lokal.** Cloud-Zugriff bräuchte einen öffentlich erreichbaren Dienst mit Anmeldung – eigenes Projekt. |
| E2 | Release-Prozess: CI-Gate vor Release (T10) und „kein Auto-Update am Sonntag“ (T34)? Standardwert des Sonntag-Schalters? | **CI-Gate: ja. Sonntag-Schalter: ja, Standard „an“** – genau das Risiko dieser App; Installation per Knopf bleibt möglich. |
| E3 | Eigene MCP-Implementierung statt `mcp`-SDK (externe Abhängigkeit, Bundle-Größe)? | **Eigene Implementierung**, SDK nur als Dev-Abhängigkeit für einen Konformitätstest. |
| E4 | Fehlende Pfade nach Import: Hinweis + [Pfad leeren] statt Änderung der Laufzeitlogik (W2)? | **Ja, Hinweis + Knopf.** Laufzeit-Fallback später separat und mit Tests. |
| E5 | Datenmodell Titelfolie: `title: {font, color, bold, italic, uppercase}` mit `null` = wie Liedtext, `title_size` bleibt flach (W4)? | **Ja.** Kein Umbenennen bestehender Schlüssel. |
| E6 | API-Schutz: Host/Origin-Prüfung jetzt, **kein** Token? | **Ja.** Token erst, wenn SongBridge je außerhalb von `127.0.0.1` erreichbar sein soll. |
| E7 | Sicherungsdatei: `pp_aliases` enthalten (Offener Punkt 4), Pfade als eigener, abwählbarer Bereich, Backups als eine Datei im Exportformat (letzte 30)? | **Ja.** |
| E8 | Über MCP dürfen ChurchTools-Adresse/Benutzer nur gelesen werden; Makro-Regeln und Pfade dürfen geändert werden? | **Ja.** Anmeldedaten bleiben in der Hand des Nutzers. |
| E9 | Dritte Aufgabe (A5) noch offen. | Bei Joschua nachfragen; ist in diesem Plan nicht enthalten. |
