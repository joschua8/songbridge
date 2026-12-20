# SongBridge

SongBridge ist die Brücke zwischen ChurchTools und ProPresenter: Hier werden Lieder vorbereitet und Ablaufpläne gepflegt, bevor sie auf die Leinwand kommen. Das Design ist dunkel, ruhig und auf einen Blick lesbar, auch wenn jemand fünf Minuten vor dem Gottesdienst noch schnell etwas ändert.

## Die Idee

Das Logo besteht aus den Zeilen eines Ablaufplans, die zusammen eine Brücke tragen. Nur die oberste Leiste ist farbig: Sie ist der Punkt, der gerade läuft. Daraus folgt die wichtigste Regel des Systems: **Der Akzent bedeutet „jetzt“.**

## Farbe

- Ansichten stehen auf `canvas`. Tiefe entsteht über Stufen: `canvas`, `surface-1`, `surface-2`, `surface-3`. Keine Schatten, keine Verläufe.
- `accent` erscheint nur an vier Stellen: oberste Leiste im Logo, die eine Hauptaktion, der laufende Punkt und der laufende Abschnitt. Der Fokusring nutzt `accent-text`.
- Akzent als Text ist immer `accent-text`; `accent` selbst ist dafür auf dunklem Grund zu schwach.
- `ready`, `warning` und `danger` zeigen nur Zustände und stehen immer mit Icon und Wort.
- Liedabschnitte werden nicht eingefärbt. Das Kürzel (`V1`, `R`, `B`) reicht und bleibt auch bei Farbenblindheit eindeutig.
- `stage` ist die Leinwand und bleibt in beiden Modi dunkel.
- Dunkel ist der Standard. Der helle Modus ist für helle Büros gedacht und nutzt dieselben Namen.

## Schrift

- Inter für alles, in 400, 500 und 600. Nicht fetter.
- JetBrains Mono nur für Uhrzeiten, Dauer, Kürzel und das Liedtext-Eingabefeld.
- `title` für den Namen der Ansicht, `heading` für Abschnitte, `label` für alles Klickbare, `body-sm` für Listen. Nichts unter 12 px.
- Die Schriftdateien liegen bei, das Programm braucht dafür kein Internet.

## Abstand und Form

- Raster von 4 px. Ansichten haben `space-xl` Rand, Karten `space-lg`, Zeilen `space-md` Polster.
- Ecken: `radius-md` für Buttons und Felder, `radius-lg` für Karten und Listen, `radius-xs` für Folien und Kürzel. `radius-pill` nur für Badges.
- Die Leiste aus dem Logo ist das einzige Schmuckelement: als Verbindungslinie und als Zeichen im Live-Badge.
- Buttons und Felder sind 40 px hoch, auf Touch-Geräten 44 px.

## Sprache

- Deutsch, kurz, konkret. Kein Ausrufezeichen, keine Emojis.
- Buttons nennen die Handlung: „Lied hinzufügen“, „An ProPresenter senden“.
- Fehler sagen, was zu tun ist: „Schriftart fehlt. Ersatz wählen.“ statt „Fehler beim Import“.
- Begriffe bleiben gleich: Ablaufplan, Lied, Abschnitt, Folie, Bibliothek, senden.

## Icons und fremde Marken

- Linien-Icons aus `Icon`, 1,75 px Strich, in Textfarbe.
- ChurchTools und ProPresenter erscheinen als Text. Ihre Logos werden nicht nachgezeichnet.

## Bausteine

`Logo`, `Icon`, `Button`, `TextField`, `Tabs`, `StatusBadge`, `SectionTag`, `ServiceRow`, `SlideCard`, `ConnectionBar`, `Sidebar`. Sie liegen als React-Komponenten in `components/bundle.js` (`window.SongBridge`), die Stile in `components/bundle.css`. Ohne React lassen sich die `sb-*`-Klassen direkt verwenden. `Programmansicht` zeigt das Zusammenspiel.

Die Logo-Dateien liegen unter `assets/Logo`. Farben, Schrift und Maße stehen in `tokens.json`.
