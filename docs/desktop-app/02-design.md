# SongBridge als Desktop-App – Design

Stand: 20.12.2026 · Status: **wartet auf Joschuas OK**

Quelle: das „SongBridge Design System“ (Upload vom 20.12.2026). Es ersetzt das bisherige Linear-System in `docs/design/` und `docs/UX-Konzept.md`. Die Dateien kommen nach `app/src/design-system/` (siehe `03-architektur.md`), und `docs/design/` wird gelöscht.

## Grundregeln aus dem Design System

- **Der Akzent bedeutet „jetzt“.** `accent` gibt es nur an vier Stellen: an der obersten Leiste im Logo, an der *einen* Hauptaktion einer Ansicht, am laufenden Punkt und am laufenden Abschnitt. Als Text steht immer `accent-text`.
- Tiefe entsteht nur über die Flächen `canvas → surface-1 → surface-2 → surface-3`. Es gibt keine Schatten und keine Verläufe.
- `ready`, `warning` und `danger` zeigen Zustände und stehen immer zusammen mit Icon und Wort (StatusBadge).
- Liedabschnitte werden nicht eingefärbt, das Kürzel (SectionTag `V1`, `R`, `B`) reicht.
- Als Schrift gibt es Inter 400/500/600 für alles und JetBrains Mono für Zeiten, Dauer, Kürzel und das Liedtext-Eingabefeld. Nichts ist kleiner als 12 px. Die Schriften liegen bei.
- Das Raster ist 4 px. Ansichten haben `space-xl` Rand, Karten `space-lg`. Buttons und Felder sind 40 px hoch.
- Die Sprache ist kurz und konkret, ohne Ausrufezeichen und ohne Emojis. Buttons nennen die Handlung, Fehler sagen, was zu tun ist.
- ChurchTools und ProPresenter erscheinen als Text, ohne ihre Logos.

## App-Symbol und Logo

| Ort | Datei aus `assets/Logo` |
|---|---|
| App-Symbol Windows (.ico mit 16–256 px) | `songbridge-app-icon.svg`, für 16–31 px `songbridge-klein-dunkel.svg` auf dem App-Hintergrund |
| App-Symbol macOS (.icns, 1024 px) | `songbridge-app-icon.png` / `.svg` |
| Installer, Fenster-Symbol unter Windows | dieselbe .ico |
| Ladebildschirm, Über-Dialog | `Logo` mit Schriftzug (`songbridge-logo-dunkel` bzw. `-hell`) |
| Seitenleiste oben | `Logo` mit 24–28 px, also die vereinfachte Marke mit Schriftzug |

Die .ico und .icns werden im Build aus den SVGs erzeugt (Skript `app/scripts/icons.mjs`) und nicht von Hand gepflegt.

## Aufbau des Fensters

```
┌──────────────┬──────────────────────────────────────────────────────┐
│ Logo         │  Titel der Ansicht                [Neben]  [Haupt]   │
│              │  ConnectionBar: ChurchTools ━━━━ ProPresenter        │
│ Ablaufplan   │  Tabs (wenn die Ansicht Unteransichten hat)          │
│ Bibliothek   │                                                      │
│ Neues Lied   │  Inhalt                                              │
│ Export       │                                                      │
│ Synchron.    │                                                      │
│ Werkzeuge    │                                                      │
│ ──────────── │                                                      │
│ Einstellungen•│                                 ┌──────────────────┐│
│ Version      │                                 │ Update bereit …  ││
└──────────────┴─────────────────────────────────┴──────────────────┘┘
```

- **Sidebar** (Baustein `Sidebar`) mit den Einträgen aus dem heutigen UX-Konzept. Unten stehen Einstellungen und, als `footer`, die Version oder „Zuletzt gesendet: 09:42“. Der Update-Punkt sitzt an „Einstellungen“.
- **ConnectionBar** oben in Ablaufplan, Export und Synchronisieren: links ChurchTools mit Anmeldestatus, rechts ProPresenter mit gefundener Bibliothek. Sie ersetzt die heutige ChurchTools-Pille. Ein Klick darauf führt zu den Einstellungen.
- Jede Ansicht hat höchstens **einen** `primary`-Button.

## Ansichten und Bausteine

| Ansicht | Bausteine | Hauptaktion (primary) |
|---|---|---|
| Ablaufplan | Termin-Auswahl (Liste aus `ServiceRow` ohne Abschnitte), dann der Ablauf als `ServiceRow`-Liste (Lied, Text, Medien; `StatusBadge` für zugeordnet/geändert/fehlt), Tabs „Ablauf / Folien“, Folien als `SlideCard` | „Playlist erstellen“ |
| Bibliothek | Suche (`TextField`), Liederliste, Detail mit `SectionTag` und `SlideCard` (Vorschau auf `stage`) | „Lied bearbeiten“ |
| Neues Lied | `Tabs` „Datei hochladen / Text eingeben“; Freitext als `TextField multiline mono`, Live-Vorschau als `SlideCard` | „Lied speichern“ |
| Formatierung & Export | Formular aus `TextField` und Auswahlfeldern, große `SlideCard`-Vorschau auf `stage` | „Exportieren“ |
| Synchronisieren | `Tabs` ① Lieder holen ② Mit ProPresenter abgleichen ③ Duplikate; Zeilen mit `StatusBadge` | je nach Reiter eine |
| Werkzeuge | Karten (`surface-1`, `radius-lg`) je Werkzeug | keine, jede Karte hat einen secondary-Button |
| Einstellungen | Gruppen: Konto (ChurchTools), Ordner, Darstellung (System/Dunkel/Hell), Sprache, Makros, Schriften, Updates | „Speichern“, falls nötig |

Fehlende Bausteine wie Auswahlfeld (Select), Schalter (Switch), Checkbox, Dialog, Hinweis/Toast, Fortschrittsbalken und Diff-Ansicht werden **im Stil des Systems** ergänzt, also nur aus Tokens, mit `radius-md`, 40 px Höhe und `control` als Rahmen. Sie liegen getrennt unter `app/src/ui/` und nicht im Design-System-Ordner, damit ein neuer Export des Design Systems sie nicht überschreibt.

## Update-Hinweis (Toast)

- Erscheint unten rechts auf `surface-3` mit `hairline-strong`, ohne Schatten.
- Text: **„Update bereit“**, darunter in `ink-muted`: „Version 2026.12.27.51 ist geladen. Neu starten, um sie zu verwenden.“
- Knöpfe: „Neu starten“ (primary, die eine Hauptaktion in diesem Moment) und „Später“ (quiet).
- Verschwindet bei „Später“. Danach bleibt der Punkt an „Einstellungen“.
- Englisch: „Update ready“ / „Version … is downloaded. Restart to use it.“ / „Restart“ / „Later“.

## Ladebildschirm und Fehlerseite

- Der Ladebildschirm zeigt das Logo in der Mitte auf `canvas` und darunter „SongBridge wird gestartet“ in `ink-subtle`. Nach 10 s kommt der Zusatz „Das dauert länger als sonst.“
- Die Fehlerseite zeigt StatusBadge `danger` mit „Backend nicht erreichbar“, dazu den Satz „SongBridge konnte den Hintergrunddienst nicht starten.“, den Knopf „Backend neu starten“ (primary), den Pfad zur Logdatei mit dem Knopf „Ordner öffnen“ und das Ende des Logs in Mono.

## Hell und Dunkel

`data-theme="light"` am Wurzel-Element schaltet um. Bei „System“ folgt die App `prefers-color-scheme` und wechselt live mit. `stage` (Folienvorschau) bleibt in beiden Modi dunkel.

## Texte und Englisch

- Alle Texte kommen aus `app/src/i18n/de.json` und `en.json`. In den Komponenten steht kein fester Text.
- Die Begriffe sind festgelegt: Ablaufplan / service plan, Lied / song, Abschnitt / section, Folie / slide, Bibliothek / library, senden / send, Playlist / playlist.
- Englisch folgt denselben Regeln: kurz, Handlung zuerst, keine Ausrufezeichen.
