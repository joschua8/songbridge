# SongBridge als Desktop-App – Architektur

Stand: 20.12.2026 · Status: **wartet auf Joschuas OK**

## Überblick

```
┌──────────────────────── SongBridge (Electron) ────────────────────────┐
│ Main-Prozess (TypeScript)                                             │
│  • startet/überwacht das Backend   • Fenster, Menü, Einzelinstanz     │
│  • Updater (Win: electron-updater, Mac: eigener)  • Speichern-Dialoge │
│        ▲ IPC (preload, contextBridge)                                 │
│        ▼                                                              │
│ Renderer: React 18 + TypeScript (Vite), Design System, i18n           │
│        │ fetch  http://127.0.0.1:<zufälliger Port>  + Token-Header    │
└────────┼──────────────────────────────────────────────────────────────┘
         ▼
┌──────────────── songbridge-backend (PyInstaller, onedir) ────────────┐
│ Flask-API wie heute (songbridge/app.py, tools.py, pptx_prep …)        │
│ ohne Browser-Start, ohne eigenen Updater, ohne alte index.html        │
└───────────────────────────────────────────────────────────────────────┘
```

Python bleibt die Fachlogik (Entscheidung Q1). Electron ersetzt das Terminalfenster, den Browser und `updater.py`. React ersetzt `songbridge/web/index.html` (3.300 Zeilen).

## Ordner im Repo

```
app/                        neu: Electron + React
  package.json              Electron, React 18, Vite, TypeScript, electron-builder, electron-updater,
                            Vitest, Testing Library, ESLint, Playwright (für den Electron-Smoke-Test)
  electron-builder.yml
  scripts/icons.mjs         .ico/.icns aus den Logo-SVGs
  src/main/                 Main-Prozess: index.ts, backend.ts, updater/{index,win,mac}.ts, window.ts, menu.ts
  src/preload/index.ts      schmale API für den Renderer (siehe unten)
  src/renderer/             React-App: views/, ui/ (ergänzte Bausteine), api/ (typisierter Client), i18n/
  src/design-system/        unverändert aus dem Export: tokens.css, bundle.css, Komponenten, Fonts, Logos
songbridge/                 Python wie heute; neu: i18n/{de,en}.json, server-Start mit Port/Token
packaging/backend.spec      PyInstaller onedir für das Backend (ersetzt SongBridge.spec)
docs/desktop-app/           diese Dokumente
```

`songbridge/web/index.html` und `updater.py` bleiben bis zum Ende von Stufe 2, damit die Hülle aus Stufe 1 schon funktioniert. Danach werden sie gelöscht.

## Backend-Prozess

- Der Build läuft mit PyInstaller im Modus **onedir**, nicht onefile. Das Backend muss dann nicht bei jedem Start ausgepackt werden, startet also schneller, und es gibt keine Probleme mit dem `_MEIPASS`-Ordner beim Update. Es liegt als `extraResources/backend/` in der App.
- Aufruf: `songbridge-backend --desktop --port 0 --token <zufällig> --watch-stdin` (Code: `songbridge/desktop.py`). Das Backend bindet an `127.0.0.1`, schreibt nach dem Start genau eine Zeile `SONGBRIDGE_READY {"port": 51234, "version": …}` auf stdout und beendet sich selbst, sobald stdin endet. Die App hält stdin offen, also bleibt auch nach einem Absturz der App kein verwaister Prozess zurück. Das funktioniert unter Windows und macOS gleich.
- Jede Anfrage braucht den Header `X-SongBridge-Token` (oder in Stufe 1 für die alte Oberfläche ein HttpOnly-Cookie, das `/?token=…` setzt), sonst kommt 403. `GET /api/desktop/busy` sagt, ob gerade Anfragen laufen (F2.6). Erlaubt ist nur die Herkunft (CORS) `app://songbridge`. So kann keine Webseite im Browser die lokale API ansprechen.
- Logs gehen nach `<DATA_DIR>/logs/backend.log` (rotierend, 5 × 1 MB). Der Main-Prozess schreibt nach `main.log` daneben.
- Überwachung: Beendet sich der Prozess unerwartet, startet der Main-Prozess ihn neu und lädt den Renderer neu. Nach zwei Fehlschlägen innerhalb von 60 s erscheint die Fehlerseite (Q14).
- Beenden: `SIGTERM` bzw. unter Windows `taskkill /T`. Nach 3 s wird das Beenden erzwungen.

## Renderer und API

- Der Renderer wird über ein eigenes Protokoll `app://songbridge/` aus den gebauten Dateien geladen, nicht über `file://`, damit CSP und CORS sauber greifen.
- Preload stellt `window.songbridge` bereit:
  - `backend: { baseUrl, token }`
  - `update: { onStatus(cb), check(), restartNow(), later() }`
  - `app: { version, platform, openExternal(url), showItemInFolder(path), openLogs() }`
  - `settings: { onLanguage(cb) }` (Main baut das Menü in der gewählten Sprache)
- `src/renderer/api/` ist ein typisierter Client für die rund 50 heutigen Endpunkte. Er ist die **Naht** für eine spätere Migration einzelner Module nach TypeScript: Die Oberfläche kennt nur diese Funktionen und nicht Flask.
- Downloads: Der Main-Prozess fängt `will-download` ab und zeigt den Speichern-Dialog mit dem zuletzt benutzten Ordner. Die Oberfläche bleibt beim heutigen Muster (Antwort als Datei).
- State: React-eigener State und ein kleiner Store pro Ansicht. Es gibt kein Redux. Server-Daten werden mit TanStack Query geladen und zwischengespeichert, damit Lade- und Fehlerzustände einheitlich sind.

## Einstellungen: Sprache und Darstellung

- `language` (`de`/`en`) und `theme` (`system`/`dark`/`light`) liegen in der bestehenden Einstellungsdatei des Backends (`/api/settings`). So gibt es nur einen Speicherort, der Main-Prozess liest sie beim Start und baut Menü und Fensterfarbe passend.
- Beim ersten Start wird `language` aus `app.getLocale()` gesetzt (`de*` → `de`, sonst `en`).

## Übersetzung (i18n)

- **Frontend:** `i18next` + `react-i18next`, Dateien `de.json`/`en.json`, Schlüssel nach Ansicht gruppiert (`plan.title`, `update.ready` …).
- **Backend:** Fehler und Meldungen werden zu Schlüsseln mit Parametern: `{"error": {"code": "ct.login_failed", "params": {...}, "message": "<deutsch>"}}`. Das Frontend übersetzt `code`. `message` bleibt als Rückfall bestehen. Texte, die das Backend in Dateien schreibt (z. B. die Notiz am Ende der Playlist), übersetzt `songbridge/i18n.py` anhand der eingestellten Sprache.
- Ein Test (Vitest und pytest) prüft, dass `de` und `en` dieselben Schlüssel haben und dass jeder im Backend benutzte `code` im Frontend vorkommt.

## Updates

### Versionen
electron-updater verlangt SemVer. Die Version wird **`JJJJ.MMTT.Lauf`**, z. B. `2026.1227.51`. Sie bleibt eindeutig und steigt immer. Auch die alte Python-App hält sie für neuer, denn ihr `version_tuple` vergleicht `(2026, 1227, 51) > (2026, 12, 20, 42)`.

### Windows
- `electron-updater` mit GitHub-Provider: `autoDownload: true`, `autoInstallOnAppQuit: true` (Q12). Bei `update-downloaded` geht der Status an den Renderer, und der Toast erscheint.
- „Neu starten“ ruft `quitAndInstall(true, true)` auf, also still installieren und danach neu starten.
- Ohne Code-Signatur zeigt Windows beim **ersten** Installieren SmartScreen („Weitere Informationen → Trotzdem ausführen“). Updates laufen danach ohne diese Abfrage.

### macOS (eigener Updater, ohne Apple-Konto)
1. Wie unter Windows das neueste Release abfragen. Asset: `SongBridge-<version>-mac-arm64.zip`.
2. Im Hintergrund nach `~/Library/Application Support/SongBridge/update/` laden, mit `ditto -x -k` entpacken und die SHA-512 aus `latest-mac.yml` prüfen.
3. Mit `xattr -dr com.apple.quarantine` die Quarantäne entfernen und die Ad-hoc-Signatur prüfen (`codesign --verify`).
4. Status „bereit“ an den Renderer melden, dann erscheint der Toast.
5. Bei „Neu starten“ oder beim Beenden startet der Main-Prozess ein kleines Shell-Skript (detached). Es wartet, bis die PID weg ist, tauscht das `.app` per `mv` aus (das alte geht in den Papierkorb-Ordner im Cache) und startet bei „Neu starten“ mit `open` neu.
6. Darf SongBridge seinen Ordner nicht beschreiben (z. B. `/Applications` ohne Rechte), lädt es nichts, sondern zeigt „Neue Version verfügbar. Herunterladen“ mit Link.
- Die App wird beim Build **ad-hoc signiert** (Apple Silicon verlangt eine Signatur). Beim ersten Öffnen nach der Installation braucht es einmal Rechtsklick → Öffnen. Weil das Update von der App selbst geladen wird und keine Quarantäne hat, sollte danach keine Abfrage mehr kommen. Das wird in Stufe 1 auf einem echten Mac geprüft (T1.9).

### develop-Builds
Builds aus `develop` und aus PRs bekommen die Version `0.0.0-dev.<Lauf>` und schalten den Updater ab.

## CI (`.github/workflows/build.yml`)

| Auslöser | Jobs | Ergebnis |
|---|---|---|
| PR nach `develop` oder `master` | check | nur Prüfungen |
| Push auf `develop` | check → build (Win, Mac) → smoke | Installer als Artefakte unter Actions |
| Push auf `master` | check → build → smoke → **release** | GitHub-Release mit Installern und `latest*.yml` |

- **check:** pytest, `tsc --noEmit`, ESLint, Vitest, Schlüssel-Test für i18n.
- **build:** PyInstaller-Backend, Icons, Vite, electron-builder (`--publish never`).
- **smoke:** Die gepackte App wird mit `--smoke-test` gestartet. Sie fährt das Backend hoch, lädt die Oberfläche, prüft `/api/config` und die gerenderte Seitenleiste und beendet sich mit Exit-Code 0. Läuft unter Windows und macOS.
- **release:** nur auf `master`. Es wird nichts veröffentlicht, wenn ein Job vorher rot ist.
- Die bisherigen Builds für `claude/**`-Branches entfallen. Geprüft wird über PRs.

## Umstieg (Stufe 1)

Eine **letzte Python-Version** wird vor dem ersten Electron-Release nach master gebracht. Ihr Updater erkennt Releases, die kein `SongBridge-Windows.zip` bzw. `SongBridge-macOS-AppleSilicon.zip` mehr enthalten, ersetzt sich dann nicht selbst, sondern zeigt oben in der Oberfläche „Neue SongBridge verfügbar. Jetzt herunterladen“ mit Link zum Installer. Die Pfade in `paths.py` bleiben gleich, ebenso der keyring-Dienstname. Damit findet die neue App die vorhandenen Daten und die Anmeldung.

## Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Mac-Selbstupdate ohne Signatur wird von macOS blockiert | Früh in Stufe 1 auf echtem Mac testen. Falls blockiert: Download und Hinweis „Neu öffnen“ wie heute. |
| Virenscanner unter Windows halten das unsignierte Backend für verdächtig | onedir statt onefile hilft. Falls es trotzdem auftritt, über die Signatur reden (Kosten, eigene Entscheidung). |
| Port-Konflikte und Firewall-Abfragen | Zufälliger Port nur auf 127.0.0.1. Dafür fragt die Windows-Firewall nicht. |
| Großer Umbau der Oberfläche führt zu Funktionsverlust | Checkliste je Ansicht in `tasks.md`. Die alte Oberfläche bleibt bis zum Ende von Stufe 2 als Rückfall erreichbar. |
| Zwei Sprachen laufen auseinander | Schlüssel-Test in der CI. |
