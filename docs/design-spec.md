# SongBridge – UI-Spezifikation (Phase 1)

Stand: 29.11.2026 · Grundlage: `docs/requirements.md` (US-1, US-2/AK-2.3, AK-2.4, AK-2.7) ·
Status: **Entwurf**

Ziel: die neuen Oberflächenteile so beschreiben, dass sie ohne Redesign in `songbridge/web/index.html`
eingebaut werden können. Es gilt: **vorhandene Klassen und Variablen wiederverwenden**. Neue Bausteine
sind unten ausdrücklich mit **NEU** markiert.

## 1. Bestehendes Design-System (Ist-Stand aus `index.html`)

### 1.1 Farb-Tokens (`:root`, Dark Mode per `prefers-color-scheme`)

| Token | Hell | Dunkel | Verwendung |
|---|---|---|---|
| `--bg` | `#f6f5f2` | `#171716` | Seitenhintergrund, Hover in Listen |
| `--panel` | `#ffffff` | `#212120` | Karten, Eingabefelder |
| `--text` / `--muted` | `#1f1d1a` / `#6d6860` | `#ecebe8` / `#a29e96` | Text / Nebentext |
| `--line` | `#e3dfd8` | `#34332f` | Rahmen, Trennlinien |
| `--accent` / `--accent-text` / `--accent-soft` | `#2f5d8a` / `#fff` / `#e5edf5` | `#7fb0e0` / `#10161c` / `#233140` | Primär, aktiv |
| `--ok`, `--warn`, `--danger` (+ `-soft`) | grün / ocker / rot | hellere Varianten | Meldungen, Badges |
| `--code` | `#f1efea` | `#1b1b1a` | Code, Log, Hilfekästen |

Gemessene Kontraste (WCAG): `--muted` auf `--panel` 5,5:1 (hell) / 6,0:1 (dunkel); `.notice`-Text auf
`-soft`-Fläche 5,2–7,1:1; Primärbutton 6,9:1 / 8,0:1. **Alle ≥ 4,5:1 – ok.**
Schwachstelle: Fokusring `outline: 2px solid var(--accent-soft)` hat im Dark Mode nur **1,2:1** zum
Panel – praktisch unsichtbar (siehe 6.1).

### 1.2 Typografie, Abstände, Radien

- Schrift: System-Stack (`-apple-system, Segoe UI, system-ui`), Basis **15px/1.5**; Monospace
  `ui-monospace, Menlo` für Code/Log (12–13px).
- Größen: `h2` 20px (Seitenkopf), `h3` 16px (Kartentitel), `legend` 12px Versalien in `--accent`,
  Labels/Nebentext 13px, Hinweise 12px.
- Abstände: Raster 4/6/8/10/12/14/16/20px; Karten-Innenabstand 20px, Feldabstand 14px (`.field`),
  Grid-Gap 16px.
- Radien: Karten 12px (`.panel`), Buttons 8px, Inputs/Notices 6px, Pills/Chips 10–20px.

### 1.3 Komponenten (vorhanden, werden wiederverwendet)

| Klasse | Zweck |
|---|---|
| `.panel.card` + `h3` + `p.lead` | Karte im Einstellungs-Grid `.settings` (auto-fit, min. 380px) |
| `.btn`, `.btn.primary`, `.btn.small`, `.btn.danger`, `.btn.danger.armed` | Buttons; `armed` = Zwei-Klick-Bestätigung („Wirklich …?“, 4 s) |
| `.btn-row` | Button-Gruppe, gap 8px |
| `.field` + `label` + `input` | Formularfeld; `.path-row` = Feld + Button |
| `.notice.ok/.warn/.error` | Inline-Meldung |
| `.badge(.info/.missing/.covered/.danger)` | Statusetikett |
| `.kv` | Schlüssel/Wert-Liste (140px + 1fr) |
| `.rows > li` | Listenzeile mit Checkbox, Titel `.ttl`, Untertitel `.sub`, Aktion rechts |
| `.log`, `.help`, `details.token` | Monospace-Log, Hilfekasten, aufklappbare Zusatzoptionen |
| `fieldset`/`legend`, `.st-row`, `.seg`, `.toggles` | Formatierungsformular (Label 1fr, Steuerung 120px) |
| `.status-box(.off)` | Statuszeile mit Ampelfläche (ok-soft / code) |

Es gibt **keinen Dialog/Modal**, kein Kopieren-in-Zwischenablage und keine Lade-Anzeige außer
`.progress` und deaktivierten Buttons.

## 2. Platzierung

Alle neuen Teile kommen in vorhandene Ansichten, keine neuen Hauptreiter:

- **Einstellungen** (`#tab-settings`, Grid `.settings`): zwei neue Karten **am Ende**, nach
  „Liederdatenbank“: (a) „Sicherung & Wiederherstellung“, (c) „Claude (MCP)“.
- **ProPresenter → Export → Formatierung** (`.style-pane`, `STYLE_FORM`): (b) im vorhandenen
  Fieldset „Titelfolie“.

## 3. (a) Einstellungen exportieren / importieren

### 3.1 Karte „Sicherung & Wiederherstellung“ (`.panel.card`)

```
Sicherung & Wiederherstellung
Alle Einstellungen als eine Datei sichern – z. B. vor einer Neuinstallation.   (p.lead)
[ Einstellungen exportieren ]  [ Einstellungen importieren … ]                (.btn-row)
Enthalten: Formatierung, Playlist & Makro-Regeln, ChurchTools-Adresse und
Benutzer, Auto-Update, Duplikat-Zuordnungen. Nicht enthalten: Passwörter, Tokens.  (12px muted)
Letzte automatische Sicherung: 29.11.2026, 09:12 · backup/…json             (12px muted)
<div id="s-cfg-msg" aria-live="polite">                                       (.notice-Bereich)
```

- „Einstellungen exportieren“: `.btn.primary.small` – lädt `SongBridge-Einstellungen-JJJJ-MM-TT.json`.
- „Einstellungen importieren …“: `.btn.small`; öffnet ein verstecktes `<input type="file"
  accept=".json,application/json">`. Die Auslassungspunkte zeigen: es folgt ein weiterer Schritt.
- Der Satz „Nicht enthalten: Passwörter“ ist Pflicht (AK-1.3) – nimmt die Sorge beim Weitergeben.

| Zustand | Darstellung |
|---|---|
| Standard | beide Buttons aktiv |
| Hover/Fokus | wie `.btn` (Rahmen `--muted`, primär `brightness(1.08)`), Fokusring nach 6.1 |
| Lädt (Export) | Button `disabled`, Text „Wird erstellt …“; danach `.notice.ok` „Gespeichert: SongBridge-Einstellungen-2026-11-29.json“ |
| Lädt (Datei prüfen) | Import-Button `disabled`, Text „Datei wird geprüft …“ |
| Fehler Export | `.notice.error` „Fehler: Einstellungen konnten nicht exportiert werden (…)“ |
| SongBridge-API nicht erreichbar | `.notice.error` mit Text, Buttons bleiben aktiv für erneuten Versuch |

### 3.2 Import-Vorschau (**NEU: Dialog** `.dialog`)

Nach erfolgreicher Prüfung der Datei (Server parst, ändert nichts) öffnet sich ein Bestätigungsdialog.
Technik: natives `<dialog>` mit `showModal()` (Fokusfalle, Esc, `::backdrop` gratis).

Neue Styles (nur Tokens, keine neuen Farben):
`.dialog { max-width: 560px; width: calc(100% - 32px); padding: 0; border: 1px solid var(--line);
border-radius: 12px; background: var(--panel); color: var(--text); box-shadow: wie .panel, stärker }`,
`.dialog::backdrop { background: rgba(0,0,0,.55) }`, Kopf/Inhalt/Fuß mit 20px Innenabstand; Fuß =
vorhandene `.actionbar` (rechtsbündig).

```
Einstellungen importieren?                                     (h3, id = aria-labelledby)
Datei: SongBridge-Einstellungen-2026-10-04.json                (muted 13px)
Erstellt mit SongBridge 1.8.2 am 04.10.2026 · Format v1
┌ .rows ───────────────────────────────────────────────────────┐
│ [x] Formatierung          ändert sich · 7 Werte   [Details ▸]│
│ [x] Playlist & Makros     ändert sich · 3 Regeln neu         │
│ [x] ChurchTools           gleich                              │
│ [x] Auto-Update           ändert sich: an → aus              │
│ [x] Duplikat-Zuordnungen  ändert sich · 12 Einträge          │
└──────────────────────────────────────────────────────────────┘
ⓘ Vorher wird automatisch eine Sicherung angelegt (backup/).   (.notice.ok – Sicherungshinweis)
⚠ Hinweis: Datei stammt aus einer älteren Version; fehlende Werte
  bekommen Standardwerte.                                      (.notice.warn, nur wenn zutreffend)
                                  [ Abbrechen ]  [ Importieren ] (.actionbar)
```

- Je Bereich eine Zeile in `.rows`: Status als `.badge` mit **Text** („ändert sich“ = `.badge.info`,
  „gleich“ = `.badge`, „nicht in Datei“ = `.badge.missing`). Bereiche ohne Änderung sind ausgegraut
  (`opacity .6`) und nicht ankreuzbar.
- „Details ▸“ = `details` mit `.ldiff`/`.kv`: alter → neuer Wert je Feld (max. 260px, scrollt).
- **Checkboxen** sind nur nötig, wenn das Backend Teilimporte kann; sonst entfallen sie (AK-1.4 verlangt
  nur Vorschau + Bestätigen). Der Import selbst bleibt „alles oder nichts“ (AK-1.6).
- „Importieren“ = `.btn.primary`; „Abbrechen“ = `.btn`. **Anfangsfokus auf „Abbrechen“** (sicherer
  Standard im Gottesdienst). Kein `armed`-Doppelklick nötig – der Dialog ist schon die Bestätigung.

| Zustand | Darstellung |
|---|---|
| Keine Änderungen | Liste zeigt alles „gleich“; `.notice` „Die Datei entspricht den aktuellen Einstellungen.“; „Importieren“ `disabled` |
| Lädt (Import läuft) | beide Buttons `disabled`, „Importieren“ → „Wird übernommen …“; Esc gesperrt |
| Erfolg | Dialog schließt; Karte zeigt `.notice.ok` „Einstellungen übernommen. Sicherung: backup/2026-11-29_0912.json“; Formular und Pill werden neu geladen (kein Neustart, AK-1.4) |
| Fehler beim Übernehmen | Dialog bleibt offen, `.notice.error` oberhalb der Actionbar: „Fehler: Import abgebrochen – es wurde nichts verändert.“ |

### 3.3 Meldungen ohne Dialog (Datei wird abgelehnt, AK-1.6)

Ungültige Dateien öffnen **keinen** Dialog, sondern eine `.notice.error` in der Karte. Text immer:
*was passiert ist* + *dass nichts verändert wurde* + *was man tun kann*.

- „Fehler: Das ist keine SongBridge-Einstellungsdatei. Es wurde nichts verändert.“
- „Fehler: Die Datei ist beschädigt (kein gültiges JSON). Es wurde nichts verändert. Bitte eine andere
  Sicherung wählen.“
- „Fehler: Die Datei stammt aus einer neueren SongBridge-Version (Format v3). Bitte zuerst SongBridge
  aktualisieren.“

### 3.4 Hinweise nach dem Import (Pfade, AK-1.8)

Pfade, die auf diesem Rechner fehlen, erscheinen als `.notice.warn` unter der Erfolgsmeldung:

```
⚠ Hinweis: 2 Ordner gibt es auf diesem Rechner nicht – die automatische Erkennung wird verwendet.
  • Lieder-Bibliothek: /Users/alt/Documents/ProPresenter/Libraries/Songs   [Zu ProPresenter ▸]
  • Stille-Bilder:     ~/Pictures/Stille                                    [Zu ProPresenter ▸]
```

„Zu ProPresenter ▸“ = `.linkbtn`, scrollt zur Karte „ProPresenter“ und fokussiert das Feld. Zusätzlich
bekommen die betroffenen Felder ihre bestehende `…-info`-Zeile mit `.badge.missing` „fehlt“.

## 4. (b) Formatierung der Titelfolie

Im Fieldset **„Titelfolie“** nach „Titelgröße (pt)“ werden vier Zeilen eingefügt (gleiche
`.st-row`-Struktur, 1fr + 120px). Datenfelder: `title.font`, `title.color`, `title.bold`,
`title.italic`; Wert `null` = **wie Liedtext** (Standard, AK-2.3: bestehende Exporte bleiben gleich).

```
TITELFOLIE
Titelfolie vor dem Liedtext        [x]
Titelgröße (pt)                    [ 72     ]
Schriftart                         [Wie Liedtext ▾]      ← <select>, 1. Option
Farbe                              [✓ wie Liedtext][■]   ← NEU .inherit-color
Fett                               [Liedtext|An|Aus]     ← .seg, 3 Optionen
Kursiv                             [Liedtext|An|Aus]     ← .seg, 3 Optionen
Autor, © und CCLI-Nr. zeigen       [x]
…
```

- **Schriftart**: vorhandener `font`-Typ, erste Option „Wie Liedtext (Helvetica)“ (Wert leer =
  `null`) – zeigt die aktuell geerbte Schrift in Klammern.
- **Farbe** (**NEU**, `.inherit-color`): Checkbox „wie Liedtext“ + vorhandener Farbwähler. Angehakt →
  Farbwähler `disabled`, zeigt die geerbte Farbe. Abhaken → Farbwähler aktiv, Startwert = Liedtextfarbe.
- **Fett / Kursiv**: bewusst **nicht** als `.toggles`-Knopf, weil der drei Zustände braucht
  (erben / an / aus). Wiederverwendet wird `.seg` mit „Liedtext“, „An“, „Aus“; „Liedtext“ ist
  vorausgewählt. Ein Tooltip/Untertitel nennt den geerbten Wert („Liedtext: nicht fett“).
- Eine eigene Einstellung (≠ null) bekommt einen 6px-Punkt in `--accent` vor dem Label plus Text im
  `title`-Attribut „eigene Einstellung“ – so ist auf einen Blick sichtbar, was abweicht.
- Unter dem Fieldset: `.linkbtn` „Titelfolie wieder wie Liedtext“ setzt alle vier auf `null`.
- Vorschau: die vorhandene Titelfolien-Kachel übernimmt die Werte sofort (heute
  `{...st.main, size: st.title_size}` → zusätzlich `title.*` überlagern, wenn ≠ null).

| Zustand | Darstellung |
|---|---|
| Standard | alle vier „wie Liedtext“, keine Akzentpunkte |
| Hover | `.seg button:hover` → Text `--text` (fehlt heute, **NEU**, 1 Zeile CSS) |
| Aktiv/gewählt | `.seg button.on` (`--accent`-Fläche) + `aria-pressed="true"` |
| Disabled | „Titelfolie vor dem Liedtext“ aus → alle Titel-Zeilen `disabled`, `opacity .5` |
| Speichern | wie heute automatisch; `#st-saved` zeigt „Gespeichert“ / „Speichert …“ |
| Fehler | ungültiger Wert (z. B. vom Server abgelehnt): Zeile bekommt `border-color: var(--danger)` **und** Text unter der Zeile „Fehler: Schriftart nicht gefunden – es bleibt ‚wie Liedtext‘.“ |
| Geändert über MCP | nach Neuladen zeigt das Formular die neuen Werte (AK-2.7); `#st-saved`: „Zuletzt geändert über Claude, 09:12“ |

## 5. (c) Karte „Claude (MCP)“

### 5.1 Aufbau (`.panel.card`)

```
Claude (MCP)                                            [● bereit] (.badge.covered / .badge)
Claude kann SongBridge-Einstellungen ändern, z. B. „mach die Titelfolie fett“.  (p.lead)
Nur auf diesem Rechner; Lieder löschen und Passwörter lesen ist nicht möglich.   (12px muted)

▸ Einrichten (Claude Desktop / Claude Code)            (details.token, zu, wenn schon genutzt)
   1. Claude Desktop → Einstellungen → Entwickler → Konfiguration bearbeiten
   2. Diesen Eintrag einfügen und Claude neu starten:
   ┌ .snippet (NEU) ──────────────────────────────────────┐
   │ { "mcpServers": { "songbridge": {                     │  [ Kopieren ]
   │     "command": "/Applications/SongBridge.app/…/sb-mcp" │
   │ } } }                                                 │
   └───────────────────────────────────────────────────────┘
   Claude Code:  claude mcp add songbridge -- <Pfad>     [ Kopieren ]

Letzte Änderungen über Claude                           (legend-Stil)
 .rows ───────────────────────────────────────────────────
 Heute 09:12  Titelfolie: Fett  Liedtext → An          [ Rückgängig ]
 Heute 09:10  Liedtext: Größe  64 → 72 pt              [ Rückgängig ]
 Gestern      Makro-Regel „Gebet“ hinzugefügt          rückgängig gemacht (.badge)
 ──────────────────────────────────────────────────────── [Alle anzeigen]
```

- Snippet-Text kommt vom Server mit dem **echten Pfad** dieses Rechners (nicht hart codiert).
- **NEU `.snippet`**: Kasten auf Basis von `.help` (Hintergrund `--code`, 6px Radius) mit `<pre>` in
  Monospace 12px, `overflow-x: auto`, Kopieren-Button `.btn.small` oben rechts.
- Statusbadge: „bereit“ (`.badge.covered`) = Server-Programm gefunden; „noch nie verbunden“ (`.badge`);
  Text steht immer im Badge, nie nur ein farbiger Punkt.
- Änderungsliste: neueste oben, max. 5 Einträge, „Alle anzeigen“ (`.linkbtn`) klappt bis 50 auf.
  Zeile = `.rows > li` ohne Checkbox (Spalten: Zeit 80px tabular-nums, Beschreibung `.ttl` mit
  `alt → neu` in `.sub`, Aktion).

### 5.2 Rückgängig

- „Rückgängig“ = `.btn.small` mit vorhandenem **`armed`-Muster**: 1. Klick → „Wirklich rückgängig?“
  (4 s), 2. Klick → stellt den gesicherten vorherigen Stand wieder her (AK-2.4).
- Rückgängig betrifft nur diese Änderung. Wurde dasselbe Feld danach erneut geändert, ist der Button
  `disabled` mit `.sub`-Text „später erneut geändert – zuerst die neuere Änderung rückgängig machen“.

| Zustand | Darstellung |
|---|---|
| Leer | `.rows .empty-row` „Noch keine Änderungen über Claude.“ |
| Lädt | „Rückgängig“ `disabled`, Text „…“; Liste währenddessen nicht neu sortieren |
| Erfolg | Zeile bekommt `.badge` „rückgängig gemacht“, Button verschwindet; `.notice.ok` „Titelfolie: Fett wieder ‚Liedtext‘.“ |
| Fehler | `.notice.error` „Fehler: Rückgängig nicht möglich (Sicherung fehlt). Es wurde nichts verändert.“ |
| Kopiert | Kopieren-Button zeigt 2 s „Kopiert ✓“; Fehlschlag (kein Clipboard-Zugriff) → Text im `<pre>` wird markiert + „Bitte mit ⌘C / Strg+C kopieren“ |
| Neue MCP-Änderung | Liste lädt beim Öffnen des Einstellungs-Reiters neu; kein Live-Push nötig (AK-2.7) |

## 6. Barrierefreiheit und Einsatz in der dunklen Technikkabine

### 6.1 Fokus (**NEU**, gilt global)

`:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }` für Buttons, `.seg`,
`.toggles`, `.linkbtn`, Checkboxen und Inputs. Ersetzt den bisherigen `--accent-soft`-Ring
(1,2:1 im Dark Mode). `--accent` erreicht 7,1:1 auf dem dunklen Panel.

### 6.2 Tastatur und Fokusreihenfolge

- Karte (a): Exportieren → Importieren → ggf. Hinweis-Links. Enter/Leertaste lösen aus.
- Dialog: Fokus startet auf „Abbrechen“; Tab-Reihenfolge Details-Links → Abbrechen → Importieren;
  Esc = Abbrechen (außer während des Imports); nach Schließen geht der Fokus zurück auf
  „Einstellungen importieren …“.
- Titelfolie: Zeilen in Lesereihenfolge; `.seg` als `role="radiogroup"` mit Pfeiltasten
  links/rechts, je Button `role="radio"` + `aria-checked` (bestehende `.seg`/`.toggles` bekommen
  dabei ebenfalls `aria-pressed`/`aria-checked` – reine Attribut-Ergänzung).
- MCP-Karte: Einrichten (summary) → Kopieren → Liste → Rückgängig je Zeile → Alle anzeigen.

### 6.3 Beschriftungen

- Jedes Steuerelement hat ein sichtbares Label (`.st-row` ist bereits `<label>`); Icon-artige Buttons
  bekommen `aria-label` („Konfiguration kopieren“, „Änderung von 09:12 rückgängig machen“).
- Dialog: `aria-labelledby` = Titel, `aria-describedby` = Sicherungshinweis.
- Meldungsbereiche (`#s-cfg-msg`, MCP-Meldungen, `#st-saved`) sind `aria-live="polite"`; Fehler im
  Dialog `role="alert"`.

### 6.4 Nicht nur Farbe

Jede `.notice` beginnt mit einem Wort: **„Fehler:“**, **„Hinweis:“**, **„Gespeichert:“**. Badges
tragen Text („ändert sich“, „fehlt“, „bereit“). Fehlerhafte Felder: rote Umrandung **plus** Text.
Eigene Titelformatierung: Akzentpunkt **plus** Tooltip/aria-Beschreibung.

### 6.5 Dunkler Raum, Bedienung unter Zeitdruck

- Dark Mode folgt dem System – keine hellen Flächen hinzufügen; Dialog-Backdrop 55 % Schwarz statt
  weiß. Keine Animationen außer vorhandenen Übergängen (0,15 s).
- Klickflächen mind. 32px hoch (`.btn.small` + Padding); Abstand zwischen „Abbrechen“ und
  „Importieren“ ≥ 8px; destruktive/umkehrbare Aktionen immer mit Zwei-Schritt (Dialog oder `armed`).
- Kein Element verschiebt sich während des Ladens (Buttons behalten Breite: `min-width` auf Text der
  längeren Variante).

## 7. Neue Bausteine im Überblick

| Baustein | Art | Begründung |
|---|---|---|
| `.dialog` (`<dialog>`) | NEU | kein Modal vorhanden; Import braucht echte Bestätigung mit Vorschau |
| `.snippet` | NEU (Variante von `.help`) | kopierbarer Code-Block mit Button |
| `.inherit-color` | NEU (Checkbox + Farbwähler in `.st-row`) | „wie Liedtext“ für Farbe |
| `:focus-visible`-Ring, `.seg button:hover` | NEU (global, 2 Regeln) | sichtbarer Fokus im Dark Mode |
| Karten, `.rows`, `.notice`, `.badge`, `.seg`, `armed`, `.linkbtn`, `details.token` | wiederverwendet | – |

Keine neuen Farb-Tokens, keine neuen Schriften, keine neuen Hauptreiter.
