# SongBridge – Getting started

SongBridge is a single program file; you do not need to install Python.
After starting it, your browser opens the user interface (http://127.0.0.1:5005).
Keep the terminal window open while you work – closing it quits the program.

The user interface is in German. The most important menu entries are translated in brackets below.

## macOS

1. Unzip the ZIP file and put `SongBridge` somewhere, e.g. into "Applications".
2. On the **first start** use **right-click → Open** and confirm with "Open"
   (the program is not signed by Apple, so macOS asks).
   If macOS still refuses: System Settings → Privacy & Security → "Open Anyway".
   Or once in Terminal:
   `xattr -d com.apple.quarantine /path/to/SongBridge`
3. From then on a double-click is enough.

Pre-built versions are only available for Macs with Apple Silicon (M1/M2/M3/M4, from late 2020).
Apple menu → "About This Mac" shows which chip your Mac has.

## Windows

1. Unzip the ZIP file and double-click `SongBridge.exe`.
2. If "Windows protected your PC" appears: "More info" → "Run anyway".

## Updates

The program updates itself: on start-up it checks GitHub for a newer version, downloads it, replaces the
program file and restarts. If it keeps running for a long time, a banner "Neue Version … verfügbar" (new version
available) with the button "Jetzt aktualisieren" (update now) appears at the top. You can switch this off and check
manually under **Einstellungen → Programm-Updates** (Settings → Program updates). For this to work, the program
file must be in a folder you are allowed to write to (e.g. Desktop, Downloads, Applications).

## Where is my data?

In the **SongBridge** folder in your home directory
(macOS: `/Users/<name>/SongBridge`, Windows: `C:\Users\<name>\SongBridge`).
If a folder **Liedbruecke** or **Liederverwaltung** from an earlier version exists, that one is used instead.

- `songs/` – the song database (.sng files)
- `app_settings.json`, `playlist_settings.json`, `export_settings.json` – settings
- `backup/` – backups of overwritten ProPresenter files and replaced songs
  (`backup/einstellungen/` holds the automatic backups of your settings)

To move to another computer, simply copy this folder.
A different location can be set with the environment variable `SONGBRIDGE_DATA`.

The ProPresenter library, the folder with the "silence" images and the ChurchTools login are configured in the
user interface under **Einstellungen** (Settings).

With the checkbox **"Passwort speichern"** (save password) at login, SongBridge stores the ChurchTools password in
the computer's keychain (macOS Keychain or Windows Credential Manager) and logs in automatically on every start –
even after rebooting the computer. The saved login can be deleted again under Settings. If two-factor
authentication is enabled in ChurchTools, automatic login only works with a saved login token.

## Backing up and restoring settings

Under **Einstellungen → Sicherung & Wiederherstellung** (Settings → Backup & restore) you can save all settings in a
single file – e.g. before reinstalling, for a new computer, or just in case.

**Back up:** click **Einstellungen exportieren** (export settings). Your browser downloads a file
`SongBridge-Einstellungen-YYYY-MM-DD.json` (usually into "Downloads"). Keep it somewhere safe, e.g. on a USB stick or
in a cloud folder.

- **Included:** formatting (including the title slide), playlist & macro rules, ProPresenter folders, ChurchTools
  address and user name, auto-update, duplicate assignments.
- **Not included:** passwords, login tokens, songs. After importing, log in to ChurchTools again. Songs are in the
  `songs/` folder – copy it along if needed (or simply run the song import from ChurchTools again).

**Restore from a file:** click **Einstellungen importieren …** (import settings) and pick the file. SongBridge checks
it first and shows in the window "Einstellungen importieren?" what would change – per area "ändert sich" (changes),
"gleich" (same) or "nicht in Datei" (not in file). Use the checkboxes to choose which areas to take over. Nothing is
changed until you click **Importieren**; **Abbrechen** (cancel) leaves everything as it is. If the file is damaged or
is not a settings file, you get an error message and nothing is changed either.

**Automatic backups:** before every import (and every restore) SongBridge automatically saves the previous state in
the data folder under `backup/einstellungen/`. The card lists them under **Letzte Sicherungen** (recent backups).
Click **Wiederherstellen** (restore) next to a backup, then once more on "Wirklich wiederherstellen? Nochmal klicken"
(really restore? click again) – the same preview window opens ("Sicherung wiederherstellen?"). So an import can
always be undone. The 30 most recent backups are kept.

**Moving to a new computer:** the ProPresenter folders (library, silence images, macro file) often have different
paths on the new computer. If a path from the file does not exist there, SongBridge shows the note "… gibt es auf
diesem Rechner nicht – SongBridge sucht automatisch" (does not exist on this computer – SongBridge searches
automatically). **Pfad leeren** (clear path) lets SongBridge find the folder by itself; **Zu ProPresenter ▸** takes
you to the field so you can enter the correct folder. Affected fields are marked "fehlt" (missing).

## Adding songs without ChurchTools

Under **Lieder → Hochladen** (Songs → Upload) drop files from CCLI SongSelect (`.usr` or `.txt`) or SongBeamer
files (`.sng`). If a song with the same title already exists, SongBridge asks: replace it (the old song is backed
up in `backup/ersetzt/`), save as a copy, or skip.

Without a file, use **Lieder → Freitext** (Songs → Free text): enter the title and lyrics. For the sections to be
recognised correctly: leave an empty line between sections, put the section name (`Strophe 1`/`Verse 1`,
`Refrain`/`Chorus`, `Bridge` …) alone on the first line, and write repetitions only as the name (e.g. `Chorus`)
instead of typing the lyrics again. A line containing only `--` starts a new slide within the same section.

**Bilingual songs:** in every section write one line of the original and below it its translation, alternating, and
tick **"Zweisprachig (Zeilen abwechselnd: Original / Übersetzung)"** (bilingual). If SongBridge detects alternating
German and English lines, it ticks the box itself and shows a note; translation lines are shown in italics in the
preview so you can check the pairing. A box you ticked or unticked yourself is never changed automatically. On
export, the translation gets the "Übersetzung (2. Sprache)" formatting and original and translation stay on the same slide.
The instructions with an example are shown right above the text box; on the right you immediately see how the
song will be saved.

## Editing songs

Every song in the library has an **Bearbeiten** (Edit) button – including songs from ChurchTools. The lyrics open
in the same format as free text. Edited ChurchTools songs are marked "bearbeitet" (edited): the song import no
longer overwrites them, even if the song changes in ChurchTools. **Original wiederherstellen** (restore original)
brings back the original ChurchTools version (it is backed up in `backup/originale/` the first time you edit).

## Slide breaks when exporting

Under **ProPresenter → Export & Formatierung → Folie → Folienumbruch** (slide break) you choose how lyrics are
split into slides:

- **Zeilenzahl** (line count): every section is split into slides with at most "Zeilen pro Folie" (lines per slide).
  With **"An Satzenden umbrechen"** (break at sentence ends, on by default) SongBridge prefers to start a new slide
  after a full stop, `!`, `?`, then after `;`/`:`, then after a comma – and avoids breaking mid-sentence where
  possible. Songs without punctuation are split evenly, as before.
- **Absatz** (paragraph): every paragraph of the song file becomes exactly one slide. If the text does not fit
  into the text box, ProPresenter automatically scales the font down.

## Macros in the service plan

Under **Einstellungen → Makros** (settings → macros) SongBridge reads the macros from ProPresenter. The most reliable
way is the **ProPresenter network**: in ProPresenter tick "Enable Network" under *Settings → Network* and enter the
port shown there (e.g. `localhost:1025`) in SongBridge. That way the macros always come with their current IDs –
newer ProPresenter versions store macros in a database and assigned new IDs during that migration. Without the
network SongBridge looks for the macro database or the older "Macros" file in the ProPresenter folder; you can also
enter the path yourself.

Existing rules with old IDs are matched by **macro name**. If a macro no longer exists, SongBridge leaves it out
instead of writing an invalid reference into the playlist.

The checkbox **Makros in Playlists einfügen** (in the settings and next to the service plan under *Automatisch
einfügen*) turns all macros off without deleting the rules.

Below,
create **rules**: *agenda item contains* (e.g. "Begrüßung") → *macro* → *type*:

- **an die Kopfzeile** (on the header): the macro fires when the header is clicked in ProPresenter (like timers).
  A pink agenda item with a macro is included automatically for this.
- **eigene Folie davor / danach** (own slide before / after): a separate playlist item with an empty slide that
  fires the macro when clicked.

In the service plan macros appear as a chip (⚡) on the agenda item or as their own row – both can be ticked or
unticked before exporting.

## Finding duplicates in ProPresenter

**ProPresenter → Duplikate** (duplicates) lists songs that exist more than once in your ProPresenter song library:
same name (also "Song (2)", "Song - Kopie", "Song copy") or the same lyrics under a different name. Tick
"Alle Bibliotheken durchsuchen" to search all libraries.

For every group SongBridge suggests one file to keep (green "behalten"). Every other file is shown **side by side**
with it, like a Git diff: left = the file to keep, right = the copy. The comparison is exact (character by character,
including punctuation) and also covers slide split, arrangement and formatting (fonts, sizes, colours, outline).
Red = only on the left, green = only on the right, yellow = changed (changed words highlighted). Each copy is marked
**identisch** (no difference at all), **nur Formatierung/Aufbau anders** (same text, different layout/formatting) or
**Text anders** (different text). "Gleiche Zeilen einklappen" (fold identical lines) hides unchanged lines.

"Identische auswählen" ticks only copies without any difference, "Alle Duplikate auswählen" ticks every file except
the suggested ones; "… löschen" (delete) has to be clicked twice. Deleted presentations are removed from the
ProPresenter library folder immediately; a safety copy is kept in `backup/geloescht/` in the data folder. If
ProPresenter still lists a deleted song, restart ProPresenter once.

**Abgleich** (library sync) remembers which file was kept instead of a deleted duplicate: the song then counts as
present ("Duplikat entfernt") and is no longer reported as missing. It also finds songs stored in ProPresenter under
a different name but with the same lyrics.

## Text formatting

Under **ProPresenter → Export & Formatierung** you can set, besides font, size and colour:
**Kontur** (outline: on/off, width, colour), **Schatten** (shadow: colour, blur, distance, opacity) and
**Abstände** (letter spacing, line spacing). The preview shows the result immediately; existing presentations change
only after exporting them again ("Abgleich" compares lyrics only, not formatting).

**Title slide:** with the checkbox **Titelfolie vor dem Liedtext** (title slide before the lyrics) every song starts
with a slide showing its title. In the **Titelfolie** section you can give it its own **Schriftart** (font),
**Farbe** (colour) as well as **Fett** (bold), **Kursiv** (italic) and **Großbuchstaben** (uppercase). Bold, italic
and uppercase each have three buttons: **Liedtext** (same as the lyrics), **An** (on) and **Aus** (off). The font
"Wie Liedtext" and the checkbox "wie Liedtext" next to the colour mean the same: the title slide looks like the
lyrics and follows them when you change the lyrics' formatting. A dot next to a field shows that it has its own
setting. **Titelfolie wieder wie Liedtext** (title slide like the lyrics again) resets all fields at once. Without
the "Titelfolie vor dem Liedtext" checkbox the fields are locked.

## PowerPoint files in a service plan

Presentations (.pptx/.ppt) attached to an event in ChurchTools are converted into images for the playlist.
This requires **LibreOffice** (free, libreoffice.org) or – on Windows only – an installed **Microsoft PowerPoint**.
Images, videos and audio work without it. They are placed at the very top of the playlist.

**PDFs** attached to the event appear in the service plan as a row with an unticked checkbox. Tick it and SongBridge
downloads the PDF when exporting and turns every page into a slide. To tick all PDFs automatically, enable
"PDFs am Termin automatisch umwandeln" (convert event PDFs automatically) on the right. Unticked PDFs and other files
(e.g. .docx) are not downloaded; their names are shown in an orange header at the end of the playlist so nothing
gets overlooked.

By default only the red headings of the service plan become playlist headers. Normal agenda items (pink) can be
added with "Auch normale Ablaufpunkte (rosa) übernehmen" (also include normal agenda items) on the right, or
individually by ticking them in the service plan.

## Technik notes from ChurchTools

Notes in the service plan's column for the **Technik** service group are copied into the song's **notes** in
ProPresenter. In the service plan they appear under the song with 🔧. This only works with **Lieder in die
Playlist-Datei packen** (pack songs into the playlist file), because the notes belong to the song file. On import
ProPresenter replaces the song in the library; songs without a Technik note come with empty notes, so no note
from the last service stays behind.

## Songs in the playlist (Windows)

On Windows, ProPresenter only shows the songs of a playlist if they are bundled with the file. That is why
"Lieder in die Playlist-Datei packen" (bundle songs into the playlist file, service plan view, right-hand side)
is enabled there. When opening it, ProPresenter asks whether existing presentations should be replaced.
On macOS the checkbox stays off – a reference to the library is enough there.

If ProPresenter on Windows asks for a **replacement font**, the songs use a font that does not exist on Windows
(e.g. Helvetica). Under **ProPresenter → Export & Formatierung** pick a font marked "(auch Windows)" (also on
Windows), e.g. Arial, export the songs again and replace them in the ProPresenter library.

## Connecting Claude

SongBridge can work together with **Claude** (Anthropic's AI assistant). You can then tell Claude e.g.
„Mach die Titelfolie fett“ ("make the title slide bold") and Claude changes the setting in SongBridge. Technically
this is called an "MCP server" – hence the card **Claude (MCP)** under **Einstellungen** (Settings). You can talk to
Claude in English or German.

**What Claude can do:**

- read and change settings – formatting (lyrics and title slide), slide breaks, playlist and macro rules etc.
- search and show songs in the song database and create a preview with the current settings.
- export the settings file (it is saved in "Downloads") and import a settings file – before importing, Claude shows
  what would change and asks you.

**What Claude cannot do:** delete anything, write into the ProPresenter library, or control ProPresenter live.
Claude never sees passwords or login tokens, and can only read (not change) the ChurchTools address and user name.

### Setting it up

Claude has to run **on the same computer** as SongBridge: the **Claude Desktop** app or **Claude Code**. Claude in
the browser (claude.ai) and Claude projects in the cloud cannot reach SongBridge.

1. In SongBridge open **Einstellungen → Claude (MCP)** and expand **Einrichten (Claude Desktop / Claude Code)**
   (set up).
2. **Claude Desktop:** in Claude go to *Settings → Developer → Edit Config*. This opens the file
   `claude_desktop_config.json` (the card shows where it is). Copy the entry from the card with **Kopieren** (copy) and
   paste it into the file. If the file already contains something, only add the `"songbridge": { … }` part inside
   `"mcpServers"`. Save the file and **quit and restart Claude completely**. "songbridge" then appears in the tool
   list in the chat.
3. **Claude Code:** copy the command from the card (it starts with `claude mcp add songbridge`) and run it in a
   terminal.

The entry contains the path to the SongBridge program file. If you move the file to another folder, copy the entry
from the card into Claude again.

Once Claude has used SongBridge, the card shows "Status: bereit – zuletzt verwendet …" (ready – last used …).

### Examples

- "Make the title slide bold." / „Mach die Titelfolie fett.“
- "The title should be yellow and in capitals; leave the lyrics as they are."
- "Show me how *Amazing Grace* looks with the current settings."
- "At most three lines per slide."
- "Back up my settings."
- "Undo the last change."

If a request is unclear (e.g. "bigger" – title or lyrics?), Claude asks. As with changes in the user interface,
existing presentations in ProPresenter only change once you export them again.

### Undoing a change

Every change made by Claude is listed in the **Claude (MCP)** card under **Letzte Änderungen** (recent changes) – with
the time and "before → after". **Rückgängig** (undo) restores the old value. If you have changed the same value
yourself in the meantime, SongBridge asks first ("Seitdem erneut geändert – trotzdem? Nochmal klicken" – changed
again since – undo anyway? click again). You can also simply ask Claude to undo the change. If Claude changes
something while you have the same page open, SongBridge shows a note instead of silently overwriting your input.

### If it does not work

- **SongBridge is not running:** Claude does not start SongBridge by itself but replies "SongBridge ist nicht
  gestartet. Bitte SongBridge öffnen und es dann erneut versuchen." (SongBridge is not running – please open it and
  try again). Open SongBridge as usual and send your request to Claude again.
- **After an update** Claude may say "SongBridge wurde aktualisiert – bitte Claude neu starten." (SongBridge was
  updated – please restart Claude). Quit Claude completely and open it again. **macOS:** after an update, open the
  new SongBridge file yourself once first (the first time again with right-click → Open); otherwise macOS may block
  the file when Claude starts it. Then restart Claude.
- **Windows:** when Claude starts, a black console window of SongBridge may open. That is the connection to Claude –
  leave it open or in the background. You still have to start the normal SongBridge user interface yourself.

## For developers

You need Python 3.12 and the developer tools:

```sh
pip install -r requirements-dev.txt
```

Run these from the repository root; all three must pass:

```sh
ruff check .            # lint
mypy                    # type check
python -m pytest        # all tests
python -m pytest -m "not slow"   # without the slower subprocess/integration tests
```

The browser end-to-end scripts in `tests/e2e/` are not collected by pytest. They need Node.js with Playwright and
Chromium (`npm install playwright` and `npx playwright install chromium`, or a global installation via `NODE_PATH`).
Each script starts SongBridge itself on a free port with a temporary data folder:

```sh
PYTHON=.venv/bin/python node tests/e2e/test_title_ui.mjs
```

The other scripts (`test_backup_ui.mjs`, `test_import_dialog.mjs`, `test_restore_ui.mjs`, `test_mcp_card.mjs`,
`test_conflict_ui.mjs`) run the same way; `SCREENSHOT_DIR=<folder>` saves screenshots.

The MCP server is started with `python -m songbridge --mcp` (packaged: `SongBridge --mcp`).

GitHub Actions (`.github/workflows/build.yml`) runs ruff, mypy and pytest on every push; the builds for macOS and
Windows additionally run `pytest -m "not slow"` and a smoke test. Releases are published only from `master`, and only
if every check passed – if anything fails, nothing is built or released, so a broken version never reaches the
automatic update.
