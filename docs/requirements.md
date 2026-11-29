# SongBridge – Anforderungen (Phase 1)

Stand: 29.11.2026 · Status: **freigegeben von Joschua am 29.11.2026** (ohne Sonntag-Sonderregel)

SongBridge ist die Brücke zwischen ChurchTools (SongBeamer-`.sng`, Ablaufpläne) und ProPresenter 7 und
übernimmt Aufgaben, die in ProPresenter umständlich sind (Formatierung, Playlists aus Ablaufplänen, Makros,
Abgleich, Duplikate). Die App läuft lokal (Flask auf `127.0.0.1:5005`, Oberfläche im Browser) und wird
**sonntagmorgens im Gottesdienst produktiv eingesetzt**. Zuverlässigkeit hat deshalb Vorrang vor neuen
Funktionen.

## 0. Ausgangslage (aus dem bestehenden Code)

- ca. 8.000 Zeilen: `songbridge/app.py` (Flask-API), `songbridge/web/index.html` (gesamte UI),
  `propresenter/` (Export, Playlist, Abgleich), `songs/` (Parser), `churchtools.py`, `updater.py`.
- **Keine Unit-Tests, kein Linter, kein Typecheck.** CI baut nur und macht einen Start-Smoke-Test.
- **Jeder Push auf `master` wird automatisch als Release veröffentlicht**, die App installiert es beim
  Start selbst. Ein fehlerhafter Merge kann so direkt vor einem Gottesdienst bei allen Nutzern landen.
- Einstellungen liegen verteilt als JSON im Datenordner (`~/SongBridge`):
  `export_settings.json` (Formatierung), `playlist_settings.json` (Playlist, Makro-Regeln, Pfade),
  `app_settings.json` (ChurchTools-Adresse, Benutzer, Auto-Update, ggf. Token), `pp_aliases.json`
  (gelöschte Duplikate). Passwörter liegen im System-Schlüsselbund.
- Die Titelfolie hat heute nur eine eigene Schriftgröße (`title_size`); Schrift, Farbe und **Fett**
  werden vom Liedtext übernommen.

## 1. Annahmen zu noch offenen Fragen

Joschua hat Frage 1 (Ziel dieser Runde) mit zwei neuen Funktionen beantwortet. Für die übrigen Fragen
gelten bis zur Antwort diese Annahmen (beim Checkpoint bestätigen oder korrigieren):

| # | Frage | Annahme |
|---|---|---|
| A1 | Releases | Release nur, wenn Tests/Lint/Typecheck grün sind; Arbeit läuft auf Feature-Branches, Merge auf `master` nur nach Joschuas OK. |
| A2 | Umgebung | macOS (Apple Silicon) und Windows, ProPresenter 7, kleines Technik-Team. |
| A3 | Testdaten | ChurchTools wird mit nachgebauten Antworten getestet; Beispieldateien werden im Repo unter `tests/fixtures/` angelegt (bei Bedarf echte Dateien von Joschua). |
| A4 | Technik | Python/Flask und die bestehende UI bleiben; neues Tooling: pytest, ruff, mypy. |
| A5 | Dritte Aufgabe | Joschua hat „drei Aufgaben“ angekündigt, aber zwei genannt. Die dritte ist noch offen. |

## 2. User Stories und Akzeptanzkriterien

### US-0 Qualitäts-Grundlage (Voraussetzung für alles Weitere)

*Als Technik-Verantwortlicher möchte ich, dass jede Änderung automatisch geprüft wird, damit am Sonntag
nichts kaputtgeht, was vorher funktioniert hat.*

- AK-0.1 `pytest`, `ruff check` und `mypy` laufen lokal mit je einem Befehl und sind grün.
- AK-0.2 Es gibt Unit-Tests mindestens für: `.sng`-Parser, Freitext-Parser, `.pro`-Export (Datei ist
  gültiges Protobuf, Titelfolie vorhanden, Formatierung angewendet), Playlist-Erzeugung,
  Laden/Speichern aller Einstellungsdateien (inkl. kaputter/fehlender Dateien).
- AK-0.3 Die CI führt Lint, Typecheck und Tests **vor** dem Build aus; schlägt ein Schritt fehl, wird
  kein Release veröffentlicht.
- AK-0.4 Bestehende Funktionen verhalten sich nach den Änderungen unverändert (Regressionstests auf
  Basis heutiger Ausgaben).

### US-1 Einstellungen sichern und wiederherstellen (Konfigurationsdatei)

*Als Nutzer möchte ich alle Einstellungen von SongBridge als eine Datei herunterladen und später wieder
importieren, damit ich nach einer Neuinstallation oder einem Rechnerwechsel sofort wieder arbeiten kann.*

- AK-1.1 In der Oberfläche gibt es „Einstellungen exportieren“: lädt **eine** Datei
  `SongBridge-Einstellungen-JJJJ-MM-TT.json` herunter.
- AK-1.2 Die Datei enthält: Export-Formatierung, Playlist-Einstellungen inkl. Makro-Regeln,
  ChurchTools-Adresse und Benutzername, Auto-Update-Einstellung, Duplikat-Zuordnungen
  (`pp_aliases`), eine Formatversion und die SongBridge-Version.
- AK-1.3 Die Datei enthält **keine** Passwörter und keine Login-Tokens.
- AK-1.4 „Einstellungen importieren“: Datei auswählen → Vorschau, welche Bereiche sich ändern →
  Bestätigen → Einstellungen sind übernommen, ohne Neustart.
- AK-1.5 Vor dem Import werden die aktuellen Einstellungen automatisch in `backup/` gesichert.
- AK-1.6 Ungültige, beschädigte oder fremde Dateien werden mit einer verständlichen Meldung abgelehnt;
  es wird dabei **nichts** verändert (alles oder nichts).
- AK-1.7 Dateien aus älteren Formatversionen werden gelesen; unbekannte Felder werden ignoriert,
  fehlende bekommen Standardwerte.
- AK-1.8 Rechnerspezifische Pfade (Bibliotheksordner, Makrodatei, Stille-Ordner) werden übernommen;
  existiert ein Pfad auf dem neuen Rechner nicht, wird das nach dem Import als Hinweis angezeigt
  (automatische Erkennung greift weiter).

### US-2 MCP-Server: Claude kann SongBridge einstellen

*Als Nutzer möchte ich Claude in Worten sagen können „mach den Text der Titelfolie fett“, und Claude ändert
die Einstellung direkt in SongBridge.*

- AK-2.1 SongBridge bringt einen MCP-Server mit, der lokal läuft (stdio) und mit der laufenden SongBridge
  über deren lokale API spricht. Er lässt sich in Claude Desktop / Claude Code mit einem dokumentierten
  Konfigurationseintrag einbinden.
- AK-2.2 Werkzeuge (mindestens):
  - Einstellungen lesen (Formatierung, Playlist, Makro-Regeln) inkl. Beschreibung jedes Felds und
    erlaubter Werte,
  - Einstellungen ändern (einzelne Felder, mit Validierung),
  - Lieder suchen und anzeigen,
  - Vorschau einer Folie/eines Lieds mit den aktuellen Einstellungen,
  - Konfiguration exportieren/importieren (US-1).
- AK-2.3 Die Titelfolie bekommt eigene Formatierungsfelder (mindestens **fett**, kursiv, Schrift, Farbe;
  Standard = wie Liedtext, damit sich bestehende Exporte nicht ändern). Beispiel: „Titelfolie fett“
  setzt `title.bold = true`; der nächste Export zeigt den Titel fett.
- AK-2.4 Jede Änderung über MCP wird validiert (ungültige Werte → Fehlermeldung, nichts gespeichert),
  im Datenordner protokolliert und ist rückgängig machbar (vorheriger Stand wird gesichert).
- AK-2.5 Der MCP-Server kann **keine** Lieder oder ProPresenter-Dateien löschen und keine Passwörter
  lesen. Schreibende Aktionen auf die ProPresenter-Bibliothek sind nicht Teil dieser Runde.
- AK-2.6 Läuft SongBridge nicht, meldet jedes Werkzeug das verständlich („SongBridge ist nicht
  gestartet“), statt abzustürzen.
- AK-2.7 Die Oberfläche zeigt Änderungen, die über MCP gemacht wurden, nach einem Neuladen an.

## 3. Nicht-Ziele (diese Runde)

- Keine neue Oberfläche und kein Framework-Wechsel.
- Kein Cloud-Zugriff: Der MCP-Server ist nur lokal auf dem Rechner mit SongBridge erreichbar; Claude im
  Browser/in der Cloud kann ihn nicht direkt nutzen.
- Keine Sicherung der Lieder in der Konfigurationsdatei (Lieder liegen im Ordner `songs/`; der kann
  weiterhin einfach kopiert werden).
- Keine Mehrbenutzer- oder Rechteverwaltung.
- Keine Änderungen am ChurchTools-Import und an der Duplikat-Logik, außer zur Fehlerbehebung.
- Kein Live-Steuern von ProPresenter über MCP (Folien schalten, Makros auslösen).

## 4. Offene Punkte für den Checkpoint

1. Dritte Aufgabe (A5).
2. Release-Steuerung (A1): reicht „nur bei grüner CI“, oder zusätzlich kein Auto-Update am Sonntag?
3. MCP nur lokal (stdio) ok? Die Alternative (über das Internet erreichbar) wäre ein externer Dienst
   mit Sicherheitsfragen und ist bewusst ausgeschlossen.
4. Gehören die Duplikat-Zuordnungen (`pp_aliases`) in die Konfigurationsdatei? (Annahme: ja.)
