# SongBridge

**The bridge between ChurchTools and ProPresenter 7.**
SongBridge pulls your songs (SongBeamer files) from [ChurchTools](https://church.tools), converts them into
ProPresenter presentations and turns a service plan into a ready-to-use ProPresenter playlist with a single click.

> SongBridge is a private project and is not affiliated with ChurchTools (ECGroup) or
> Renewed Vision (ProPresenter).
>
> The user interface is currently in **German**, since ChurchTools is mainly used by churches in
> German-speaking countries.

---

## Features

| Area | What it does |
|---|---|
| **Service plan → playlist** | Pick an event in ChurchTools → review its service plan (agenda) → download a `.proPlaylist`. Headings (red) become playlist headers – normal agenda items can be added with a toggle –, songs link to the presentations that already exist in your ProPresenter library. |
| **Automatic items** | The Lord's Prayer presentation is added under "Vaterunser" (found by its CCLI number), and a random image from your "silence" folder is added under every item containing "Stille". |
| **Event files** | PowerPoint, Keynote, images, videos and audio attached to the event in ChurchTools are downloaded and placed at the very top of the playlist. Presentations are converted into slide images. PDFs can be converted on demand (one slide per page, tick them in the plan or enable it in the settings). Word files etc. are not downloaded but listed in a note at the end. |
| **Song matching** | ChurchTools song name ↔ presentation: exact, ignoring punctuation/CCLI numbers, bilingual titles, similar names ("please check"). Every match can be changed in the UI. |
| **Song import** | Downloads all SongBeamer files (`.sng`) from ChurchTools into a local song database; every later import only fetches new and changed songs. |
| **Song upload** | Add songs without a `.sng` via drag & drop as a CCLI SongSelect file (`.usr`/`.txt`) or `.sng`. If a song with the same title exists, you can replace it (with backup), keep both or skip it. |
| **Free text** | Paste lyrics; sections (verse, chorus, bridge …) are detected automatically, with live preview and formatting hints; bilingual lyrics (original/translation alternating) are recognised for German/English. `--` on its own line starts a new slide within a section. |
| **Editing** | Edit any song (including ChurchTools songs) as free text; the import never overwrites edited songs and the original can be restored. |
| **Export to ProPresenter** | `.sng` → `.pro` with configurable formatting (font, size, colours, slide breaks by line count (preferring sentence ends) or by paragraph with automatic font scaling, text box positioned with the mouse), slide preview and hot keys per song part (verse 1 = A, chorus = C, bridge = B …). |
| **Library sync** | Compares the song database with your ProPresenter song library: what is missing, what has different lyrics – and updates it on request (with backup). |
| **Macros** | Rules like "agenda item contains *Begrüßung* → macro *Licht Einlass*" add ProPresenter macros to the playlist automatically – as an action on the header or as an own slide before/after; each can be unticked before exporting. |
| **Duplicates** | Finds presentations that exist more than once in ProPresenter (same name incl. "Song (2)"/"Song - Kopie", or same lyrics), shows a Git-style side-by-side diff against the suggested keeper (exact text, slide split, arrangement, formatting) and deletes the selected copies from the library (safety copy in a backup folder; "select identical"/"select all" included). |
| **Text formatting** | Font, size, colour, bold/italic/uppercase, outline (stroke), shadow (colour, blur, distance, opacity), letter and line spacing – with live preview. |
| **Fonts** | Detects which fonts are installed on the PC, finds fonts used in presentations that are missing (library `.pro`, `.pro`/PowerPoint files attached to events) and replaces them with the closest installed font – automatically when building a playlist, or on demand for the whole library (originals are backed up first). Custom replacements can be set. |
| **Tools ("Werkzeuge")** | Standalone helpers: convert PDF/PowerPoint/Keynote into slide images (ZIP) or a ProPresenter presentation, and download videos/audio via yt-dlp (only own or licensed content – you are responsible for YouTube's terms and copyright). |
| **Self-updating** | The app downloads new versions from GitHub Releases in the background and asks to restart. |

## Installation

Download the installer from [**Releases**](../../releases/latest):

- **Windows:** `SongBridge-Setup-<version>.exe` – installs for the current user, no administrator rights needed.
  If you see "Windows protected your PC": "More info" → "Run anyway" (only on the first install).
- **macOS (Apple Silicon):** `SongBridge-<version>-mac-arm64.dmg` – drag SongBridge into Applications and open it
  the first time with **right-click → Open** (the app is not notarized by Apple).

SongBridge is a desktop app (Electron) with the Python backend bundled – nothing else needs to be installed.
It downloads updates in the background and shows "Update bereit" (update ready) with a restart button; if you
choose "later", the update is installed when you quit. Macs with an Intel processor are no longer supported by
the pre-built releases; you can still [run SongBridge from source](#running-from-source).

For PowerPoint files attached to a service plan you need [LibreOffice](https://www.libreoffice.org) (free) or –
on Windows only – an installed Microsoft PowerPoint. Images, videos and audio work without it.

A step-by-step guide for end users is included in every release: [`docs/GUIDE.md`](docs/GUIDE.md)
(German: [`docs/ANLEITUNG.md`](docs/ANLEITUNG.md)).

## Usage

### Playlist for a service ("Gottesdienst → Ablaufplan")

1. Select an event. The service plan appears together with the match for each song:
   green = found, yellow = similar name (please check), red = missing.
2. If necessary, fix matches via "ändern" (change) and tick/untick items.
3. Click **".proPlaylist herunterladen"** on the right and open the file in ProPresenter (double-click it or drag it
   into the playlist list).

> **Windows:** ProPresenter on Windows only shows the songs of a playlist if they are bundled with it.
> That is why "Lieder in die Playlist-Datei packen" (bundle songs into the playlist file) is enabled on Windows;
> ProPresenter asks whether existing presentations should be replaced when you open it. On macOS it stays off
> (otherwise duplicates would be created).

### Maintaining songs

- **Abgleich → Synchronisieren → ① ChurchTools:** downloads all `.sng` files (only new/changed ones after the first run).
- **Lieder → Neues Lied → Datei hochladen:** drop SongSelect or `.sng` files.
- **Lieder → Neues Lied → Text eingeben:** type or paste lyrics – the format is explained above the text box.
- **Lieder → Formatierung & Export:** select songs, adjust formatting, download a ZIP of `.pro` files
  and import it into ProPresenter.
- **Abgleich → Synchronisieren → ② ProPresenter:** shows the differences between the database and your ProPresenter library.

### Data

Songs and settings are stored in the `SongBridge` folder in your home directory (or `Liedbruecke`/`Liederverwaltung`
from earlier versions). To move to another computer, simply copy that folder. A different location can be set with
the environment variable `SONGBRIDGE_DATA`.

Nothing is sent anywhere except to your own ChurchTools instance and – for update checks – to the GitHub API.
A saved ChurchTools password is kept in the operating system's keychain (macOS Keychain / Windows Credential
Manager). Only if no keychain is available (e.g. Linux without a Secret Service) it falls back to
`credentials.json` in the data folder, readable only by your user.

## Running from source

Tested with Python 3.12 (the version used for the releases).

```sh
git clone https://github.com/joschua8/songbridge.git
cd songbridge
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m songbridge          # opens http://127.0.0.1:5005
```

On macOS you can also double-click `SongBridge.command`.

### Running the desktop app from source

```sh
cd app
npm install
npm run dev        # builds and starts Electron; the backend runs as `python -m songbridge --desktop`
```

Set `SONGBRIDGE_PYTHON` if your Python with the requirements is not `python3` (e.g. `../.venv/bin/python`).
`npm run typecheck`, `npm run lint` and `npm test` check the app, `python -m pytest tests` the backend.

### Building the installers

```sh
pip install pyinstaller
pyinstaller --noconfirm --clean packaging/backend.spec      # -> dist/songbridge-backend/
cd app && npm run dist                                     # -> app/release/
```

Work happens on `develop`; pushes there are built and tested by GitHub Actions (installers as artifacts).
Only a push or merge to `master` is published as a GitHub Release, which the installed apps update from.
Plan and architecture: [`docs/desktop-app/`](docs/desktop-app/).

### Project layout

```
songbridge/
  app.py                 Flask web server + API for the UI
  desktop.py             start as background service of the desktop app (port, token, stdin watch)
  churchtools.py         ChurchTools REST client, song import with change detection
  songs/                 SongBeamer (.sng) and SongSelect parsing, free-text parser
  propresenter/          .pro export, .proPlaylist builder, library sync, protobuf definitions
  web/index.html         the whole user interface (single page)
  updater.py             self-update of the old single-file program (until the new UI replaces it)
app/                     desktop app: Electron main process, preload, React UI, design system, updater
packaging/               PyInstaller spec of the backend and entry point
docs/                    end-user guide (English + German)
```

## Credits

- **[greyshirtguy/ProPresenter7-Proto](https://github.com/greyshirtguy/ProPresenter7-Proto)** – the
  reverse-engineered protobuf definitions of the ProPresenter 7 file format. Without them, converting SongBeamer
  files into ProPresenter presentations (and writing playlists) would not be possible.
  The generated `*_pb2.py` files in `songbridge/propresenter/proto/` are under greyshirtguy's MIT licence
  (see [`LICENSE-ProPresenter7-Proto`](songbridge/propresenter/proto/LICENSE-ProPresenter7-Proto)).
  Thank you!
- [ChurchTools](https://church.tools) for its open REST API.
