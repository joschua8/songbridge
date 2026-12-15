# SongBridge – UX-Konzept

Ziel: Weniger nebeneinander, klarer Weg von ChurchTools bis ProPresenter, hochwertige Optik (Design-System „Linear“, nur Dunkel, siehe `docs/design/`).

## Probleme der alten Oberfläche

- 4 Bereiche und 9 Unterreiter in zwei Leisten; „ProPresenter“ vermischte Abgleich, Duplikate und Export.
- Der Weg ChurchTools → Liederdatenbank → ProPresenter war auf zwei Bereiche verteilt und nicht als Ablauf erkennbar.
- „Hochladen“ und „Freitext“ sind dieselbe Aufgabe (Lied erfassen), lagen aber getrennt.
- Der Wochenablauf (Ablaufplan) steckte unter „ChurchTools“, nicht vorne.

## Neue Struktur: Seitenleiste nach Aufgaben

| Gruppe | Eintrag | Inhalt (Sektion) | Aufgabe |
|---|---|---|---|
| Gottesdienst | Ablaufplan | `tab-plan` | Wöchentlich: Termin wählen, Playlist laden. Startseite bei Anmeldung |
| Lieder | Bibliothek | `tab-songs` | Suchen, ansehen, bearbeiten |
| Lieder | Neues Lied | `tab-upload` + `tab-freetext` | Umschalter „Datei hochladen / Text eingeben“ |
| Lieder | Formatierung & Export | `tab-export` | Folienlayout, Vorschau, .pro-Export |
| Abgleich | Synchronisieren | `tab-import`, `tab-ppdiff`, `tab-dupes` | 3-Schritt-Pipeline (siehe unten) |
| Werkzeuge | Werkzeuge | `tab-tools` | PDF/PowerPoint → Bilder, YouTube, Schriften |
| unten | ChurchTools-Status, Einstellungen | `tab-settings` | Anmeldung, Ordner, Makros, Updates |

Begründung: Die Gruppen entsprechen dem, was Ehrenamtliche tun („Sonntag vorbereiten“, „Lied erfassen“, „Daten abgleichen“), nicht den Systemen (ChurchTools, ProPresenter). Einstellungen und Verbindungsstatus sind selten, aber immer erreichbar – deshalb unten.

## Synchronisieren als Pipeline

```
① ChurchTools  →  ② Liederdatenbank → ProPresenter  →  ③ Aufräumen
   Lieder holen      Lieder anlegen/aktualisieren        Duplikate löschen
```

- Drei verbundene Schritt-Karten oben, jede mit einem Satz Erklärung und einem Status (z. B. „12 zu laden“, „Alles abgeglichen“, „Noch nicht geprüft“).
- Klick auf eine Karte zeigt darunter den jeweiligen Schritt (`showTab('import' | 'ppdiff' | 'dupes')`); die Seitenleiste bleibt auf „Synchronisieren“.
- Die Seitenleiste zeigt am Eintrag eine Zahl, wenn Handlungsbedarf bekannt ist.

## Seitenaufbau (einheitlich)

- Seitenkopf: Titel (24 px, 600), ein Satz Beschreibung in `ink-subtle`, rechts höchstens ein primärer Button.
- Leerzustände nennen den Grund und die nächste Aktion (z. B. nicht angemeldet → Button „Zu den Einstellungen“).
- Responsiv: unter 900 px nur Symbole in der Seitenleiste.

## Kompatibilität

- Alle Sektions-IDs, Element-IDs und `open…Tab()`-Funktionen bleiben; `showTab(name)` und `data-goto` funktionieren unverändert.
- Gespeicherte Ansicht (`localStorage tab`) wird weiter gelesen; unbekannte Namen fallen auf die Startseite zurück. Die alte Struktur `views` wird ignoriert.
- Start: letzte Ansicht, sonst „Ablaufplan“ (angemeldet) bzw. „Bibliothek“.

## Visuelle Regeln (Kurzfassung)

| Element | Regel |
|---|---|
| Hintergrund | `canvas` #010102, Karten `surface-1` + 1 px `hairline`, keine Schatten, keine Verläufe |
| Akzent | `primary` nur für primäre Buttons, Fokusring, aktive Navigationsmarke, Links |
| Status | success/warn/danger als gedämpfte Tönung (Fläche ~10 % Deckkraft) und immer mit Text |
| Listen | kompakte Zeilen, Haarlinien, Hover = eine Fläche heller, Auswahl = `surface-2` + 2 px Marke links |
| Typo | Titel 24/600, Text 14–15, Hinweise 12, Eyebrow 13/500 +0,4 px in `ink-subtle` |
| Schriften | Nur Systemschriften (SF Pro / Segoe UI), keine Webfonts – die App läuft offline |

## Werkzeuge (neu)

| Karte | Zweck | Backend |
|---|---|---|
| PDF/PowerPoint → Bilder | Folien als ZIP oder `.pro` | `POST /api/tools/slides` |
| Video von YouTube laden | Video oder Ton, Fortschritt, Download | `/api/tools/youtube…`, `/api/tools/info` |
| Schriften prüfen & ersetzen | Fehlende Schriften finden, Ersatz wählen, Bibliothek reparieren | `/api/fonts…` |

Fehlt ein Endpunkt oder Programm, zeigt die Karte „noch nicht verfügbar“ bzw. eine Erklärung statt eines Fehlers.
