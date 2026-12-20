# SongBridge als Desktop-App – Anforderungen

Stand: 20.12.2026 · Status: **wartet auf Joschuas OK** (Checkpoint vor der Umsetzung)

Grundlage: Joschuas Nachricht vom 20.12.2026 und die zwei Grill-Runden im Projekt-Thread „SongBridge als Electron-App neu aufbauen“. Alle Empfehlungen wurden angenommen, Q2 mit „Windows **und** macOS“.

Nicht Teil dieses Umbaus: die PowerPoint-Themen (Textüberlauf, Animationen). Sie werden in einem eigenen Thread bearbeitet und landen ebenfalls über `develop`.

## Ziel

SongBridge wird von „Python-Programm mit Terminalfenster und Browser-Oberfläche“ zu einer richtigen Desktop-App: ein Fenster, ein App-Symbol, ein Installer. Nach der Installation braucht es nichts weiter. Funktionen bleiben gleich, Aussehen und Bedienung werden mit dem neuen Design System neu gebaut. Dazu kommen Englisch als Sprache und Updates im Hintergrund.

## Entscheidungen (aus den Grill-Runden)

| # | Thema | Entscheidung |
|---|---|---|
| Q1 | Backend | Python bleibt. Es wird mit PyInstaller gebaut und als unsichtbarer Hintergrundprozess mitgeliefert. Electron und React übernehmen Fenster und Oberfläche. Ob später nach TypeScript migriert wird, entscheidet sich Modul für Modul, der PowerPoint-Teil zuletzt. |
| Q2 | Plattformen | Windows (x64) und macOS (Apple Silicon). |
| Q3 | Mac-Updates | Kein Apple-Konto. Ein eigener Updater lädt im Hintergrund, entfernt die Quarantäne-Markierung und ersetzt die App (Muster aus dem heutigen `updater.py`). |
| Q4 | Windows-Paket | Installer pro Benutzer (NSIS): ohne Admin-Rechte, mit Startmenü- und Desktop-Eintrag. |
| Q5 | PowerPoint | LibreOffice wird **nicht** mitgeliefert. PowerPoint auf dem Windows-PC reicht. Ist keins von beiden da, sagt SongBridge das klar. |
| Q6 | Umstieg | Die letzte Python-Version zeigt „Neue SongBridge herunterladen“ mit Link. Danach wird einmal von Hand installiert. Daten (`~/SongBridge`), Einstellungen und das Passwort im Schlüsselbund werden übernommen. |
| Q7 | Oberfläche | Alle heutigen Funktionen und Ansichten bleiben. Sie werden mit den Bausteinen des Design Systems neu gebaut. |
| Q8 | Darstellung | Einstellung „System / Dunkel / Hell“, Standard ist Dunkel. |
| Q9 | Sprache | Deutsch und Englisch, mit Umschalter in den Einstellungen. Übersetzt werden die ganze Oberfläche und alle Meldungen vom Backend. Beim ersten Start gilt die Systemsprache, sonst Deutsch. |
| Q10 | Fenster | Schließen beendet SongBridge samt Backend. Kein Symbol in Taskleiste oder Menüleiste. |
| Q11 | Reihenfolge | Stufe 1: Hülle, Installer, Updater, CI. Stufe 2: React-Oberfläche. Stufe 3: Englisch. Jede Stufe kommt per PR nach `develop`. Nach `master` geht es erst nach Joschuas Test auf dem Windows-PC. |
| Q12 | „Später“ | Das Update wird beim nächsten Beenden still installiert. Bis dahin zeigt ein Punkt in der Seitenleiste, dass es bereitliegt. |
| Q13 | Suchen | Kurz nach dem Start, danach alle 6 Stunden. Zusätzlich gibt es „Nach Updates suchen“ in den Einstellungen. |
| Q14 | Absturz | Stürzt das Backend ab, startet SongBridge es automatisch neu. Klappt das zweimal hintereinander nicht, erscheint eine Fehlerseite mit „Backend neu starten“ und dem Pfad zur Logdatei. |
| – | App-Symbol | Das eigene Logo (`songbridge-app-icon` aus dem Design System) erscheint unter Windows und macOS als App-Symbol: Dock, Taskleiste, Startmenü, Installer, Fenster. |

## Funktionale Anforderungen

### F1 Desktop-App
- F1.1 Doppelklick auf SongBridge öffnet ein Fenster mit der Oberfläche. Es gibt kein Terminal und keinen Browser mehr.
- F1.2 Während das Backend startet, ist ein Ladebildschirm mit Logo zu sehen. Ziel: unter 5 s bis zur Oberfläche.
- F1.3 Es läuft nur eine Instanz. Ein zweiter Start holt das vorhandene Fenster nach vorne.
- F1.4 Fenstergröße und -position werden gespeichert. Mindestgröße: 1024 × 680.
- F1.5 Wo die Oberfläche heute Dateien herunterlädt (Playlist, ZIP, .pro), fragt die App mit dem Speichern-Dialog des Systems. Der zuletzt benutzte Ordner wird vorgeschlagen.
- F1.6 Links nach außen (ChurchTools, GitHub, Hilfe) öffnen im Standard-Browser.
- F1.7 Das App-Menü auf dem Mac und das Fenstermenü unter Windows sind minimal: Über SongBridge, Nach Updates suchen, Einstellungen, Beenden, Bearbeiten (Kopieren und Einfügen), Ansicht (Zoom, Neu laden).

### F2 Updates
- F2.1 Updates kommen aus den GitHub-Releases von `joschua8/songbridge`, wie heute.
- F2.2 Gesucht wird kurz nach dem Start und danach alle 6 Stunden. Geladen wird im Hintergrund, ohne die Arbeit zu stören.
- F2.3 Ist das Update fertig geladen, erscheint unten rechts ein Hinweis: „Update bereit. Neu starten, um Version X zu verwenden.“ mit den Knöpfen **Neu starten** und **Später**.
- F2.4 Bei „Später“ wird das Update beim nächsten Beenden installiert. Bis dahin zeigt ein Punkt neben „Einstellungen“ in der Seitenleiste, dass ein Update bereitliegt.
- F2.5 In den Einstellungen stehen die aktuelle Version, der Update-Status und der Knopf „Nach Updates suchen“. Automatische Updates lassen sich ausschalten. Eine Sonntags-Sperre gibt es nicht (abgelehnt am 29.11.).
- F2.6 Läuft gerade eine längere Aktion (Playlist bauen, Import, PowerPoint vorbereiten), wartet „Neu starten“, bis sie fertig ist, und sagt das.
- F2.7 Builds aus `develop` aktualisieren sich nie selbst und werden nie als Release veröffentlicht.

### F3 Oberfläche
- F3.1 Alle heutigen Ansichten bleiben erhalten: Ablaufplan, Bibliothek, Neues Lied (Datei/Text), Formatierung & Export, Synchronisieren (Import, Abgleich, Duplikate), Werkzeuge, Einstellungen. Funktionsumfang wie in der README.
- F3.2 Gebaut wird ausschließlich mit Tokens und Bausteinen des Design Systems (siehe `02-design.md`).
- F3.3 Darstellung „System / Dunkel / Hell“ in den Einstellungen.
- F3.4 Bedienung mit der Tastatur: sichtbarer Fokusring, Tab-Reihenfolge, Escape schließt Dialoge.

### F4 Sprache
- F4.1 Einstellung „Sprache: Deutsch / English“. Sie wirkt sofort, ohne Neustart.
- F4.2 Übersetzt werden die Oberfläche, das Menü, die Update-Hinweise und alle Fehler- und Statusmeldungen vom Backend.
- F4.3 Nicht übersetzt werden Inhalte: Liedtexte, Namen aus ChurchTools und ProPresenter sowie die Abschnittsnamen in `.pro`-Dateien.
- F4.4 Fehlt eine Übersetzung, erscheint der deutsche Text. Ein Test prüft, dass beide Sprachdateien dieselben Schlüssel haben.

### F5 Umstieg von der Python-Version
- F5.1 Die letzte Version der Python-App sucht wie bisher nach Updates. Findet sie ein Release im neuen Format, zeigt sie oben einen Hinweis mit Link zum Installer, statt sich selbst zu ersetzen.
- F5.2 Die neue App nutzt denselben Datenordner (`~/SongBridge` bzw. ältere Namen, siehe `paths.py`) und denselben Schlüsselbund-Eintrag.
- F5.3 Einstellungen, die die alte Oberfläche nur im Browser gespeichert hat (localStorage: letzter Reiter u. ä.), gehen verloren. Das ist akzeptiert, es sind nur Komfort-Werte.

## Nicht-funktionale Anforderungen

- N1 **Nichts nachinstallieren:** Python, alle Python-Pakete, yt-dlp, Schriften der Oberfläche und Electron sind im Paket. Optional bleiben nur PowerPoint und LibreOffice (für PowerPoint-Dateien) sowie ffmpeg (Videos zusammenführen). Die Werkzeuge zeigen wie heute, was fehlt.
- N2 **Offline:** Die Oberfläche braucht kein Internet, auch keine Schriften aus dem Netz. Internet ist nur für ChurchTools, Updates und YouTube nötig.
- N3 **Sicherheit:** Das Backend hört nur auf 127.0.0.1, auf einem zufälligen Port, und nimmt nur Anfragen mit einem Zugangsschlüssel an, den die App beim Start erzeugt. In Electron gelten `contextIsolation`, kein `nodeIntegration` und eine Content-Security-Policy.
- N4 **Stabilität am Sonntag:** Ein Release entsteht nur durch einen Merge nach `master`, und vorher muss die CI grün sein (Tests, Typprüfung, Lint, Smoke-Test der gepackten App).
- N5 **Größe:** Installer unter 250 MB je Plattform.
- N6 **„Funktioniert“** heißt: Build, Typprüfung, Lint und Tests laufen wirklich grün, und der Smoke-Test startet die gepackte App.

## Abnahme (Joschua auf dem Windows-PC, vor dem Merge nach master)

1. Installer aus den Actions von `develop` installieren. Die alten Daten und die ChurchTools-Anmeldung sind da.
2. Einen Ablaufplan laden und die Playlist in ProPresenter öffnen.
3. Ein Lied per Freitext anlegen und als .pro exportieren.
4. Zwischen Deutsch und Englisch sowie zwischen Hell und Dunkel umschalten.
5. Ein Test-Release (Pre-Release) wird im Hintergrund gefunden, der Hinweis erscheint, „Neu starten“ installiert es.
6. Dasselbe auf dem Mac.
