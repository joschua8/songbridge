# SongBridge als Desktop-App – Aufgaben

Stand: 20.12.2026 · Status: **wartet auf Joschuas OK**. Erst danach beginnt die Umsetzung.

Regeln: Jede Stufe kommt als eigener PR nach `develop`, kleinere Teil-PRs sind erlaubt. „Fertig“ heißt, die CI ist grün (Tests, Typprüfung, Lint, Smoke-Test der gepackten App). Nach `master` geht es erst nach Joschuas Abnahme (`01-anforderungen.md`, Abschnitt Abnahme).

## Stufe 0 – Arbeitsweise (dieser PR)

- [x] T0.1 Branch `develop` angelegt (Stand von master)
- [x] T0.2 CI: Releases nur von master. Builds für develop und PRs als Artefakte, keine Builds mehr für `claude/**`
- [x] T0.3 Anforderungen, Design, Architektur und Aufgaben in `docs/desktop-app/`

## Stufe 1 – Hülle, Installer, Updater, CI

Ziel: Die heutige Oberfläche läuft im Electron-Fenster, mit Installer, App-Symbol und Hintergrund-Updates. Fachlich ändert sich nichts.

- [x] T1.1 `app/` anlegen: Electron, Vite, React, TypeScript, ESLint, Vitest, electron-builder. Skripte `dev`, `build`, `lint`, `typecheck`, `test`
- [x] T1.2 Backend-Start: `--port 0 --token --watch-stdin`, Zeile `SONGBRIDGE_READY`, Token-Prüfung und CORS in Flask, Logdatei. pytest dafür
- [x] T1.3 `packaging/backend.spec` (PyInstaller onedir). electron-builder übernimmt es als `extraResources`
- [x] T1.4 Main-Prozess: Einzelinstanz, Fenster (Größe merken), Ladebildschirm, Backend starten, überwachen und neu starten, Fehlerseite (Q14), Menü, Speichern-Dialog für Downloads, externe Links
- [x] T1.5 Übergang: Das Fenster zeigt vorerst die alte `index.html` aus dem Backend, über eine Token-Weitergabe. Ziel ist nur, dass Stufe 1 allein benutzbar ist
- [x] T1.6 App-Symbol: `scripts/icons.mjs` erzeugt .ico/.icns aus `songbridge-app-icon.svg` und `songbridge-klein-dunkel.svg`. Eingebunden in Installer, Fenster, Dock und Taskleiste
- [x] T1.7 Versionen `JJJJ.MMTT.Lauf` in der CI. develop-Builds `0.0.0-dev.<Lauf>`
- [x] T1.8 Updater Windows: electron-updater (GitHub), Hintergrund-Download, Toast „Update bereit“, Später = beim Beenden installieren, Punkt in der Seitenleiste, „Nach Updates suchen“, Warten auf laufende Aktionen (F2.6)
- [~] T1.9 Updater macOS (gebaut und getestet; offen: Test auf echtem Mac): eigener Updater (Download, SHA-512, ditto, xattr, codesign verify, Austausch-Skript), Rückfall „Herunterladen“ bei fehlenden Schreibrechten. Die App wird in `scripts/sign-mac.mjs` ad hoc signiert, die CI prüft die ZIP wie der Updater. **Auf echtem Mac testen**, über einen Test-Kanal (Umgebungsvariable `SONGBRIDGE_UPDATE_URL` auf ein Pre-Release)
- [x] T1.10 CI-Workflow wie in der Architektur: check → build (Win, Mac) → smoke (`--smoke-test`) → release nur auf master, Assets inkl. `latest.yml`/`latest-mac.yml`
- [x] T1.11 (PR #31 direkt nach master, muss vor dem ersten Electron-Release gemergt sein) Letzte Python-Version: Der Updater zeigt bei Releases im neuen Format den Hinweis „Neue SongBridge verfügbar“ mit Link, statt sich zu ersetzen. **Muss vor dem ersten Electron-Release auf master sein**
- [x] T1.12 README, ANLEITUNG und GUIDE: Installation per Installer, erste Abfrage von SmartScreen bzw. Gatekeeper, Umstieg

## Stufe 2 – Neue Oberfläche mit dem Design System

Ziel: React-Oberfläche mit allen heutigen Funktionen. Danach werden `songbridge/web/index.html` und `updater.py` gelöscht.

- [x] T2.1 Design System nach `app/src/design-system/` übernehmen (Tokens, CSS, Komponenten als TS-Quellcode statt `window.SongBridge`, Fonts lokal). `docs/design/` und `docs/UX-Konzept.md` entfernen
- [x] T2.2 Fehlende Bausteine in `app/src/ui/`: Select, Switch, Checkbox, Dialog, Toast, Progress, Diff-Ansicht, Dateiablage (Drag & Drop). Mit Vitest- und Testing-Library-Tests
- [x] T2.3 Typisierter API-Client für alle Endpunkte (`app/src/renderer/api/`) + TanStack Query
- [x] T2.4 Rahmen: Sidebar, ConnectionBar, Darstellung System/Dunkel/Hell, Toast-Bereich, Tastatur und Fokus
- [x] T2.5 Ansicht **Ablaufplan** (Termine, Ablauf, Zuordnung der Lieder, Makros, Medien, Playlist erstellen)
- [x] T2.6 Ansicht **Bibliothek** (Suche, Detail, bearbeiten, wiederherstellen, löschen)
- [x] T2.7 Ansicht **Neues Lied** (Datei hochladen inkl. Konfliktfrage, Freitext mit Live-Vorschau)
- [x] T2.8 Ansicht **Formatierung & Export** (alle Formatoptionen, Textbox mit der Maus positionieren, Vorschau, Hotkeys, Export)
- [x] T2.9 Ansicht **Synchronisieren** (Lieder holen, Abgleich mit ProPresenter, Duplikate mit Diff)
- [x] T2.10 Ansicht **Werkzeuge** (Folien, PowerPoint für ProPresenter, YouTube, Schriften)
- [x] T2.11 Ansicht **Einstellungen** (ChurchTools, Ordner, Darstellung, Makros, Schriften, Updates)
- [x] T2.12 Abgleich Funktion für Funktion gegen die README-Tabelle, danach alte Oberfläche und `updater.py` löschen

## Stufe 3 – Englisch

- [x] T3.1 i18next einrichten. Alle Texte aus Stufe 2 nach `de.json`, Sprache in `/api/settings`, Erkennung beim ersten Start
- [x] T3.2 Backend: Fehlercodes statt fester Texte (`songbridge/i18n.py`, `{code, params, message}`), Dateitexte (Playlist-Notiz u. ä.) je nach Sprache
- [x] T3.3 `en.json` schreiben, mit festen Begriffen (siehe Design)
- [x] T3.4 Menü und Update-Hinweise im Main-Prozess übersetzen, Umschalten ohne Neustart
- [x] T3.5 Schlüssel-Tests (Frontend und Backend) in der CI

## Abschluss

- [ ] T4.1 Joschuas Abnahme auf Windows und Mac (siehe Anforderungen)
- [ ] T4.2 Merge develop → master. Zuerst kommt die letzte Python-Version (T1.11), danach der erste Electron-Release
