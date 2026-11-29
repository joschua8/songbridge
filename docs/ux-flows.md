# SongBridge – UX-Flows (Phase 1)

Stand: 29.11.2026 · Grundlage: `docs/requirements.md` (US-1, US-2) · Status: Entwurf

Ziel: Die neuen Funktionen fügen sich ohne neue Navigation in die bestehende Oberfläche ein. Wer
SongBridge sonntags bedient, soll nichts Neues lernen müssen; alles Neue liegt dort, wo man es heute
schon suchen würde.

## 0. Wiederverwendete Muster aus `index.html`

| Muster | Heute verwendet für | Neu verwendet für |
|---|---|---|
| Karte `.panel.card` mit `h3` + `p.lead` im Reiter **Einstellungen** | ChurchTools, ProPresenter, Makros, Updates | Karten „Sicherung“ und „Claude (MCP)“ |
| Meldungen `.notice` / `.notice ok` / `.notice warn` / `.notice error` | Ergebnisse, Fehler | Import-Ergebnis, Pfad-Hinweise, Fehler |
| Zweimal-klicken-Bestätigung (`.armed`, „Wirklich …? Nochmal klicken“, 5 s) | Duplikate löschen | „Sicherung wiederherstellen“ |
| Status rechts im Kopf (`#st-saved`: „Ändert …“ / „Gespeichert ✓“) | Formatierung | bleibt; zusätzlich „Von Claude geändert“ |
| Formularzeilen aus `STYLE_FORM` (`font`, `color`, `toggles` F/K/AA) | Liedtext, Übersetzung | neue Titelfolien-Felder |
| `details.token` (eingeklappter Zusatzbereich) | Arbeitsordner, Login-Token | Konfigurationseintrag für Claude |

Ton: Du-Form, kurze Sätze, Dateinamen in `<code>`, keine Fachbegriffe ohne Erklärung („MCP“ immer
mit „Claude“ zusammen nennen).

## 1. Informationsarchitektur

```
Einstellungen (Hauptbereich, nur ein Unterreiter)
├─ ChurchTools-Anmeldung        (unverändert)
├─ ProPresenter                 (unverändert)
├─ Makros                       (unverändert)
├─ Programm-Updates             (unverändert)
├─ Sicherung                    NEU  → US-1
│    Einstellungen exportieren · Einstellungen importieren · Letzte Sicherungen
├─ Claude (MCP)                 NEU  → US-2
│    Status · Konfigurationseintrag · Letzte Änderungen durch Claude (mit „Rückgängig“)
└─ Liederdatenbank              (unverändert, bleibt unten)

ProPresenter → Export & Formatierung → Formatierung
└─ Fieldset „Titelfolie“        ERWEITERT → AK-2.3 (Schrift, Farbe, Stil F/K/AA)
```

Begründung: „Sicherung“ und „Claude“ sind seltene Einrichtungsaufgaben, keine Sonntagsaufgaben – sie
gehören in **Einstellungen**, nicht in einen eigenen Hauptbereich. Die Kopfzeile von
**Einstellungen** wird ergänzt zu: „Anmeldung bei ChurchTools, Ordner der ProPresenter-Bibliothek,
Sicherung und Claude.“

## 2. US-1 Einstellungen sichern und wiederherstellen

### 2.1 Karte „Sicherung“

```
Sicherung
Alle Einstellungen als eine Datei – für eine Neuinstallation oder einen neuen Rechner.
Passwörter und Login-Tokens sind nicht enthalten.
[Einstellungen exportieren]  [Einstellungen importieren …]
▸ Letzte Sicherungen (3)
```

### 2.2 Flow A – Exportieren (AK-1.1, AK-1.2, AK-1.3)

1. Klick auf **Einstellungen exportieren** → Button zeigt „Wird erstellt …“ (deaktiviert).
2. Browser lädt `SongBridge-Einstellungen-2026-11-29.json` herunter (gleicher Download-Weg wie
   `.proPlaylist`).
3. Darunter `.notice ok`: „SongBridge-Einstellungen-2026-11-29.json heruntergeladen. Enthält:
   Formatierung, Playlist & Makro-Regeln, ChurchTools-Adresse und Benutzer, Auto-Update,
   12 Duplikat-Zuordnungen. **Nicht enthalten:** Passwort, Login-Token, Lieder.“
4. Hinweis (muted): „Lieder liegen im Ordner `songs/` – den bei Bedarf einfach mitkopieren.“

Die Aufzählung im Erfolgstext ist bewusst konkret: Der Nutzer sieht ohne die Datei zu öffnen, dass
Passwörter fehlen (AK-1.3) und dass er sich nach dem Import neu anmelden muss.

### 2.3 Flow B – Importieren (AK-1.4, AK-1.5, AK-1.7, AK-1.8)

1. Klick auf **Einstellungen importieren …** → Dateiauswahl des Systems (`accept=".json"`).
2. Datei wird hochgeladen und **nur geprüft**, nichts gespeichert. Button: „Wird geprüft …“.
3. Unter den Buttons erscheint die **Vorschau** als Liste, ein Eintrag je Bereich:

   ```
   Datei vom 12.10.2026 · SongBridge 1.8.2 · Formatversion 1
   ☑ Formatierung            7 Werte ändern sich (z. B. Schriftart: Arial → Montserrat)
   ☑ Playlist & Makro-Regeln 4 Regeln (heute: 2)
   ☑ ProPresenter-Ordner     2 Pfade ändern sich  ⚠ 1 Ordner gibt es hier nicht
   ☑ ChurchTools             Adresse und Benutzer bleiben gleich
   ☑ Auto-Update             an → aus
   ☑ Duplikat-Zuordnungen    12 (heute: 0)
   Unverändert: –
   [Übernehmen]  [Abbrechen]
   ```
   - Bereiche ohne Unterschied stehen gesammelt unter „Unverändert“ und sind nicht anwählbar.
   - Häkchen erlauben, einzelne Bereiche auszulassen (z. B. Pfade beim Rechnerwechsel). Standard:
     alle an.
4. **Übernehmen** → SongBridge sichert zuerst den aktuellen Stand nach
   `backup/einstellungen/2026-11-29_1032/` (AK-1.5), dann werden alle angehakten Bereiche in einem
   Schritt geschrieben.
5. Ergebnis `.notice ok`: „Einstellungen übernommen. Der vorherige Stand ist gesichert
   (`backup/einstellungen/…`).“ Alle Karten in **Einstellungen** werden neu geladen, ebenso
   Formatierung und Bibliotheksliste – **kein Neustart** (AK-1.4).
6. Gab es Hinweise, folgt je Hinweis ein `.notice warn` (siehe 2.5). Fehlt die ChurchTools-Anmeldung,
   wird die bestehende Meldung „Nicht bei ChurchTools angemeldet“ in der Karte ChurchTools angezeigt;
   der Benutzername ist bereits vorausgefüllt.

**Abbrechen** oder erneutes Auswählen einer Datei verwirft die Vorschau ohne Änderung.

### 2.4 Flow C – Import rückgängig machen

„▸ Letzte Sicherungen“ (aufklappbar, `details`) listet die letzten 10 automatischen Sicherungen:
„29.11.2026 10:32 · vor Import“ / „… · vor Änderung durch Claude“. Je Zeile
**Wiederherstellen** mit Zweimal-Klick („Wirklich wiederherstellen? Nochmal klicken“). Die
Wiederherstellung läuft wie ein Import (inkl. eigener Sicherung davor) – so ist auch sie umkehrbar.

### 2.5 Edge Cases US-1

| Fall | Verhalten / Text | AK |
|---|---|---|
| Keine Sicherungen vorhanden | „▸ Letzte Sicherungen“ zeigt „Noch keine – entsteht automatisch vor jedem Import.“ | AK-1.5 |
| Datei ist kein JSON / abgeschnitten | `.notice error`: „Die Datei lässt sich nicht lesen. Ist es die von SongBridge exportierte `.json`-Datei?“ Keine Vorschau, nichts geändert. | AK-1.6 |
| Gültiges JSON, aber fremd (z. B. `export_settings.json` direkt, andere App) | `.notice error`: „Das ist keine SongBridge-Sicherung (Kennung fehlt). Bitte eine Datei wählen, die über *Einstellungen exportieren* erstellt wurde.“ | AK-1.6 |
| Einzelner Wert ungültig (z. B. `title_size: 9000`, Farbe „blau“) | Ganze Datei abgelehnt: „Die Datei enthält ungültige Werte: Formatierung → Titelgröße (9000, erlaubt 8–300). Es wurde nichts geändert.“ Max. 5 Fehler auflisten, Rest „… und 3 weitere“. | AK-1.6 |
| Ältere Formatversion | Vorschau normal, Kopfzeile ergänzt: „Ältere Sicherung (Formatversion 0) – fehlende Werte bekommen Standardwerte.“ | AK-1.7 |
| Unbekannte Felder (neuere Version / Tippfehler) | Werden ignoriert; muted-Hinweis in der Vorschau: „2 unbekannte Einträge werden ignoriert.“ | AK-1.7 |
| Neuere Formatversion als die App | Vorschau mit `.notice warn`: „Die Sicherung stammt aus einer neueren SongBridge (2.0). Erst aktualisieren empfohlen.“ Import möglich, Unbekanntes wird ignoriert. | AK-1.7 |
| Pfad existiert auf diesem Rechner nicht (Bibliothek, Makrodatei, Stille-Ordner, Arbeitsordner) | Pfad wird übernommen; danach je Pfad `.notice warn`: „Den Ordner `/Users/alt/…/Songs` gibt es auf diesem Rechner nicht – SongBridge sucht automatisch. [Pfad leeren]“. Dieselbe Info erscheint im bestehenden `#s-songlib-info` usw. | AK-1.8 |
| Datei enthält ein Passwort/Token (manuell eingefügt) | Feld wird ignoriert, nicht gespeichert; muted-Hinweis „Anmeldedaten in der Datei wurden ignoriert.“ | AK-1.3 |
| Schreiben schlägt mittendrin fehl (Platte voll, Rechte) | Bereits geschriebene Dateien werden aus der Sicherung zurückgeholt; `.notice error`: „Import fehlgeschlagen: … Es gilt weiter der vorherige Stand.“ | AK-1.6 |
| Datei > 5 MB oder falscher Typ (`.pro`, `.zip`) | Sofort `.notice error` „Das ist keine Einstellungsdatei.“ ohne Upload. | AK-1.6 |
| Import, während im Reiter Formatierung noch „Ändert …“ läuft | Ausstehende Speicherung wird vor der Prüfung ausgelöst, damit die Vorschau den echten Stand vergleicht. | AK-1.4 |

## 3. US-2 Claude stellt SongBridge ein (MCP)

### 3.1 Karte „Claude (MCP)“

```
Claude (MCP)
Claude Desktop oder Claude Code auf diesem Rechner kann SongBridge-Einstellungen lesen und ändern –
z. B. „Mach die Titelfolie fett“. Claude kann nichts löschen und sieht keine Passwörter.
Status: ● Bereit – zuletzt verwendet heute 10:41      (oder: ○ Noch nie verwendet)
▸ In Claude einrichten
▸ Letzte Änderungen durch Claude (2)
```

„▸ In Claude einrichten“ (`details.token`) enthält:
1. Den fertigen Konfigurationseintrag mit dem **echten Pfad dieses Rechners**, Button **Kopieren**:
   ```json
   { "mcpServers": { "songbridge": { "command": "/Applications/SongBridge", "args": ["--mcp"] } } }
   ```
2. Zwei Kurzanleitungen:
   - **Claude Desktop:** Einstellungen → Entwickler → Konfiguration bearbeiten → Eintrag einfügen →
     Claude neu starten. Im Chat erscheint „songbridge“ in der Werkzeugliste.
   - **Claude Code:** im Terminal `claude mcp add songbridge -- /Applications/SongBridge --mcp`.
3. Hinweis (muted): „SongBridge muss dafür laufen. Claude im Browser (claude.ai) kann SongBridge nicht
   erreichen – nur Claude-Programme auf diesem Rechner.“ (Nicht-Ziel „Kein Cloud-Zugriff“.)

Dasselbe kommt als neuer Abschnitt „Claude einbinden“ in `docs/ANLEITUNG.md` (AK-2.1).

### 3.2 Flow D – Einrichten (AK-2.1)

1. Nutzer öffnet **Einstellungen → Claude (MCP) → In Claude einrichten**, klickt **Kopieren**
   → Button zeigt kurz „Kopiert ✓“.
2. Fügt den Eintrag in Claude Desktop ein, startet Claude neu.
3. Erster Test im Chat: „Welche Schrift hat die Titelfolie in SongBridge?“ → Claude ruft
   „Einstellungen lesen“ auf und antwortet: „Die Titelfolie übernimmt die Schrift vom Liedtext
   (Montserrat, 72 pt, nicht fett).“
4. In SongBridge wechselt der Status auf „● Bereit – zuletzt verwendet gerade eben“.

### 3.3 Flow E – „Mach die Titelfolie fett“ (AK-2.2, AK-2.3, AK-2.4, AK-2.7)

```
Du:     Mach in SongBridge den Text der Titelfolie fett.
Claude: [Werkzeug: Einstellungen lesen]  [Werkzeug: Einstellung ändern title.bold = true]
        Erledigt: Die Titelfolie ist jetzt fett (vorher: wie Liedtext, nicht fett).
        Gilt ab dem nächsten Export. Rückgängig: sag „mach das rückgängig“ oder in SongBridge
        unter Einstellungen → Claude (MCP) → Letzte Änderungen.
Du:     Zeig mir, wie „Way Maker“ jetzt aussieht.
Claude: [Werkzeug: Lieder suchen „Way Maker“]  [Werkzeug: Vorschau Titelfolie]
        Titelfolie: „Way Maker“ – Montserrat 96 pt, fett, weiß, zentriert.
```

Regeln für die Werkzeug-Antworten (damit Claude gut formulieren kann):
- Jede Änderung liefert **vorher → nachher** und eine Änderungs-Nummer zurück.
- Mehrdeutige Bitten („mach es größer“) → Werkzeug „Einstellungen lesen“ liefert Feldbeschreibungen
  und erlaubte Werte; Claude fragt nach, statt zu raten (Titel oder Liedtext?).
- Mehrere Felder in einer Bitte („fett und gelb“) werden als **eine** Änderung gespeichert und
  zusammen rückgängig gemacht.

**Was der Nutzer danach in SongBridge sieht (AK-2.7):**
- Ist der Reiter **Export & Formatierung** offen, zeigt der Kopf neben „Formatierung“ beim nächsten
  Fokussieren des Browserfensters: `.notice` „Claude hat die Formatierung geändert (Titelfolie: fett).
  [Neu laden]“. Nach Neuladen (oder Reiterwechsel) steht im Fieldset **Titelfolie** der Stil-Knopf
  **F** aktiv, die Vorschau zeigt den fetten Titel.
- Wichtig: Solange diese Meldung steht, speichert das Formular **nicht** automatisch, damit eine
  ältere Browser-Ansicht Claudes Änderung nicht überschreibt (siehe Widerspruch W1).

### 3.4 Neue Felder im Fieldset „Titelfolie“ (AK-2.3)

```
Titelfolie
  Titelfolie vor dem Liedtext   ☑
  Schriftart                    [wie Liedtext ▾]     ← neu, erste Option „wie Liedtext“
  Titelgröße (pt)               [96]
  Farbe                         ☐ eigene  [■]        ← neu, Farbwähler erst aktiv bei „eigene“
  Stil                          [F] [K] [AA]  ↺ wie Liedtext   ← neu
  Autor, © und CCLI-Nr. zeigen  ☑
  …
```
- Standard ist überall „wie Liedtext“ – bestehende Exporte bleiben unverändert.
- Stil-Knöpfe zeigen vererbte Werte gedämpft (wie Liedtext an = halbtransparent „on“); ein Klick
  macht den Wert eigen, „↺ wie Liedtext“ setzt alle drei auf Vererben zurück.
- „Auf Beispiel zurücksetzen“ setzt auch die Titelfelder auf „wie Liedtext“.

### 3.5 Flow F – Rückgängig (AK-2.4)

- **Im Chat:** „Mach das rückgängig.“ → Werkzeug „Änderung rückgängig“ (letzte Änderung oder Nummer)
  → „Titelfolie wieder wie Liedtext (nicht fett).“
- **In SongBridge:** „▸ Letzte Änderungen durch Claude“ listet aus dem Protokoll im Datenordner
  (`mcp_log.jsonl`): „Heute 10:41 · Titelfolie: Stil fett → an  [Rückgängig]“. Rückgängig ohne
  Zweimal-Klick (ist selbst wieder umkehrbar); danach Zeile durchgestrichen mit „rückgängig gemacht“.
- Wurde das Feld seitdem erneut geändert (in der UI oder von Claude), fragt die Zeile:
  „Seitdem erneut geändert – trotzdem auf den Stand von 10:41 setzen? Nochmal klicken“.
- Leerer Zustand: „Claude hat noch nichts geändert.“

### 3.6 Edge Cases US-2

| Fall | Verhalten / Text | AK |
|---|---|---|
| SongBridge läuft nicht | Jedes Werkzeug antwortet: „SongBridge ist nicht gestartet. Bitte SongBridge öffnen und es dann erneut versuchen.“ Claude gibt das weiter; kein Absturz, keine Python-Fehlermeldung. | AK-2.6 |
| SongBridge startet gerade / Update läuft | „SongBridge startet gerade (oder installiert ein Update). Bitte in einer Minute erneut versuchen.“ | AK-2.6 |
| Ungültiger Wert („Titelgröße 900“, „Farbe himmelblau“) | Werkzeug-Fehler mit erlaubtem Bereich: „Titelgröße muss zwischen 8 und 300 pt liegen. Nichts gespeichert.“ Claude schlägt einen gültigen Wert vor. | AK-2.4 |
| Unbekanntes Feld („Titel blinkend“) | „Diese Einstellung gibt es nicht. Verfügbare Felder für die Titelfolie: …“ | AK-2.2, AK-2.4 |
| Schrift nicht installiert | Wie in der UI: Liste der Werkzeug-Antwort enthält nur installierte Schriften; sonst Fehler „Schrift ‚X‘ ist auf diesem Rechner nicht installiert.“ | AK-2.4 |
| Bitte um Löschen („lösch das Lied Way Maker“, „räum Duplikate auf“) | Es gibt kein solches Werkzeug; Claude erklärt: „Das kann ich über SongBridge nicht – bitte unter ProPresenter → Duplikate selbst löschen.“ | AK-2.5 |
| Bitte um Passwort | „Einstellungen lesen“ liefert nur „Passwort gespeichert: ja/nein“, nie den Wert. | AK-2.5 |
| Bitte, Folien live zu schalten / Makro auslösen | Kein Werkzeug; Claude verweist auf ProPresenter (Nicht-Ziel). | AK-2.5 |
| Lied-Suche ohne Treffer | „Kein Lied zu ‚Wey Meiker‘. Ähnlich: Way Maker.“ (gleiche Suche wie Bibliothek) | AK-2.2 |
| Liederdatenbank leer | Suche/Vorschau: „Die Liederdatenbank ist leer – erst Lieder aus ChurchTools importieren.“ Vorschau der Titelfolie mit Beispieltitel bleibt möglich. | AK-2.2 |
| Export/Import über Claude | Export schreibt die Datei in den Downloads-Ordner und nennt den Pfad. Import zweistufig: erst Vorschau wie Flow B an Claude zurück, Claude zeigt sie und fragt; erst „Ja“ übernimmt (mit Sicherung). | AK-2.2, AK-1.4, AK-1.5 |
| Protokoll-Datei fehlt/kaputt | Wird neu angelegt; „Letzte Änderungen“ zeigt „Ältere Einträge konnten nicht gelesen werden.“ Änderungen bleiben möglich. | AK-2.4 |
| Gleichzeitige Änderung UI + Claude | Letzte Speicherung gewinnt, aber die UI speichert nach einer Claude-Änderung erst nach „Neu laden“ (3.3). | AK-2.7 |

## 4. Nachweis der Akzeptanzkriterien

| AK | Abschnitt |
|---|---|
| AK-1.1 | 2.2 |
| AK-1.2 | 2.2 (Erfolgstext), 2.3 (Vorschau-Bereiche) |
| AK-1.3 | 2.1, 2.2, 2.5 |
| AK-1.4 | 2.3, 2.5, 3.6 |
| AK-1.5 | 2.3 Schritt 4, 2.4, 2.5 |
| AK-1.6 | 2.5 (kaputt, fremd, ungültig, Schreibfehler) |
| AK-1.7 | 2.5 (ältere/neuere Version, unbekannte Felder) |
| AK-1.8 | 2.3 Schritt 6, 2.5 (Pfad fehlt) |
| AK-2.1 | 3.1, 3.2 |
| AK-2.2 | 3.3, 3.6 |
| AK-2.3 | 3.3, 3.4 |
| AK-2.4 | 3.3, 3.5, 3.6 |
| AK-2.5 | 3.1, 3.6 |
| AK-2.6 | 3.6 |
| AK-2.7 | 3.3, 3.6 |

## 5. Widersprüche und offene Fragen zu `requirements.md`

- **W1 Autosave überschreibt Claude-Änderungen.** Die Formatierung speichert 500 ms nach jeder
  Eingabe den *ganzen* Stand aus dem Browser (`PUT /api/export/settings`). Ist der Reiter vor einer
  MCP-Änderung geöffnet, macht die nächste Eingabe Claudes Änderung still rückgängig. „Nach einem
  Neuladen sichtbar“ (AK-2.7) reicht daher nicht; Vorschlag in 3.3 (Hinweis + Autosave pausieren).
- **W2 Nicht existierende Pfade vs. bestehende Validierung.** AK-1.8 verlangt, nicht vorhandene Pfade
  zu übernehmen. `PUT /api/playlist/settings` lehnt solche Pfade heute ab („Den Ordner … gibt es
  nicht“), und ein gesetzter Pfad schaltet die automatische Erkennung ab („automatisch“ = leer).
  „Automatische Erkennung greift weiter“ gilt nur, wenn SongBridge einen fehlenden Pfad zur Laufzeit
  wie leer behandelt – das muss die Technik bestätigen; sonst bietet der Hinweis „[Pfad leeren]“.
- **W3 Import über MCP vs. Vorschau/Bestätigung.** AK-2.2 fordert Import per Claude, AK-1.4 eine
  Vorschau mit Bestätigung. Lösung hier: zweistufiges Werkzeug (prüfen → bestätigen) im Chat.
- **W4 „Standard = wie Liedtext“ braucht einen dritten Zustand.** `title.bold = true` setzt ein
  Feld voraus, das auch „nicht gesetzt“ kennt; ein reines true/false würde beim ersten Speichern
  den vererbten Wert festschreiben. Außerdem heißt das bestehende Feld flach `title_size`, das
  Beispiel nutzt verschachtelt `title.bold` – Benennung vereinheitlichen.
- **W5 Erwartung des Nutzers vs. Nicht-Ziel Cloud.** Joschua schreibt „dass *du* darauf zugreifen
  kannst“ – gemeint ist vermutlich auch dieser Claude im Projekt (Cloud). Laut Nicht-Zielen geht das
  nur mit Claude Desktop/Code auf dem SongBridge-Rechner. Beim Checkpoint ausdrücklich bestätigen.
- **W6 Rückgängig nach Import** ist nur als Sicherung (AK-1.5) gefordert, nicht als Funktion in der
  Oberfläche; Flow C schlägt „Letzte Sicherungen → Wiederherstellen“ vor.
