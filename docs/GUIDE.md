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

To move to another computer, simply copy this folder.
A different location can be set with the environment variable `SONGBRIDGE_DATA`.

The ProPresenter library, the folder with the "silence" images and the ChurchTools login are configured in the
user interface under **Einstellungen** (Settings).

With the checkbox **"Passwort speichern"** (save password) at login, SongBridge stores the ChurchTools password in
the computer's keychain (macOS Keychain or Windows Credential Manager) and logs in automatically on every start –
even after rebooting the computer. The saved login can be deleted again under Settings. If two-factor
authentication is enabled in ChurchTools, automatic login only works with a saved login token.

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

## Preparing PowerPoint files for ProPresenter

**Tools → PowerPoint für ProPresenter vorbereiten** turns a `.pptx` into `<name>_propresenter.pptx` that imports
cleanly into ProPresenter "as presentation": all non-text elements of a slide are flattened into one background
image (rendered with PowerPoint on Windows, otherwise with a built-in Python renderer), text stays editable with its
inherited formatting written out explicitly, missing fonts are replaced (metric-compatible first). Every text is
measured with a safety margin for ProPresenter (max. 85 % of the box height, 95 % of the width): boxes grow first,
"no wrap" boxes get a fitting width, table rows grow with their content, and only then is the font shrunk (down to
50 %). Slides with click animations are split into one slide per click step, each showing what is visible after
that click (`"split_animations": false` turns this off). A German report lists replaced fonts, merged slides, animations and warnings.
Command line: `python -m songbridge.pptx_prep file.pptx [--renderer powerpoint|libreoffice|python] [--font-dir DIR]`.
