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

- **Service plan → playlist:** turn a ChurchTools service plan into a ready-to-use `.proPlaylist` with one click.
- **Event files:** PowerPoint, Keynote, PDFs, images, videos and audio attached to the event land at the top of the playlist.
- **PowerPoint for ProPresenter:** prepares `.pptx` files so ProPresenter imports them cleanly, with text staying editable
  (one background image per slide, missing fonts replaced, text boxes fitted, click animations split into slides).
- **Song import and matching:** downloads all SongBeamer songs from ChurchTools and matches them to your ProPresenter library.
- **Add and edit songs:** upload SongSelect/`.sng` files or paste lyrics; sections are detected automatically.
- **Export to ProPresenter:** `.sng` → `.pro` with your own formatting, slide preview and hot keys.
- **Library care:** sync lyrics with ProPresenter, find duplicates and replace missing fonts (with backups).
- **Macros:** add ProPresenter macros to the playlist automatically based on agenda items.
- **Self-updating:** new versions are downloaded in the background.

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
```

The backend has no user interface of its own; it is started by the desktop app.

### Running the desktop app from source

```sh
cd app
npm install
npm run dev        # builds and starts Electron; the backend runs as `python -m songbridge --desktop`
```

### Running the interface in the browser (development)

```sh
cd app
npm run web        # starts the backend and the Vite dev server together, opens http://localhost:5173
```

Changes to the interface show up immediately (hot reload), and you can use the browser's developer tools.
Updates, "open logs" and the app menu are not available there. Ctrl+C stops both the backend and Vite.
`SONGBRIDGE_WEB_PORT` changes the port. The backend only accepts that address while `npm run web` runs.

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
  app.py                 Flask API for the desktop app
  i18n/                  backend messages in German and English (de.json, en.json)
  desktop.py             start as background service of the desktop app (port, token, stdin watch)
  churchtools.py         ChurchTools REST client, song import with change detection
  songs/                 SongBeamer (.sng) and SongSelect parsing, free-text parser
  propresenter/          .pro export, .proPlaylist builder, library sync, protobuf definitions
app/                     desktop app: Electron main process, preload, React UI (DE/EN), design system, updater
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
