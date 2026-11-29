#!/usr/bin/env python3
"""Generate the golden master of the .pro export (docs/architecture.md 3.2, AK-0.4).

For every tests/fixtures/sng/*.sng and every style in VARIANTS this writes

    tests/fixtures/golden/export_<fixture stem>__<variant>.pro   (binary, as written by SongBridge)
    tests/fixtures/golden/export_<fixture stem>__<variant>.json  (intermediate protobuf text format)

tests/test_export.py compares the current export byte for byte against these files.

Only run this deliberately, and only with a reason in the commit message: regenerating the golden
files accepts whatever the current code produces as the new truth.

    python tests/tools/make_golden.py            # (re)write the golden files
    python tests/tools/make_golden.py --check    # only compare, exit 1 on any difference

Determinism / normalisation: the export needs **no** normalisation. All UUIDs come from uuid5 over
the song key (export._uid), the export writes no timestamps, the slide frame comes from the bundled
template, and the Presentation message has no map fields (so protobuf serialises it in a fixed
order). The styles below set no machine-dependent value; the song key and presentation name are
derived exactly like the CLI (export.main) does it: key = file path relative to the songs folder,
name = export_name() without ChurchTools index.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

TESTS_DIR = Path(__file__).resolve().parent.parent
SNG_DIR = TESTS_DIR / "fixtures" / "sng"
GOLDEN_DIR = TESTS_DIR / "fixtures" / "golden"
PREFIX = "export_"

if __name__ == "__main__":
    # Importing songbridge reads the data folder from the environment. The export itself never touches
    # it, but never let a standalone run point at a real data folder (same idea as tests/conftest.py).
    os.environ["SONGBRIDGE_DATA"] = tempfile.mkdtemp(prefix="songbridge-golden-")
    os.environ.pop("EXPORT_SETTINGS", None)
    sys.path.insert(0, str(TESTS_DIR.parent))

from songbridge.propresenter.export import ExportStyle, export_name, song_to_pro  # noqa: E402
from songbridge.songs.sng import read_sng  # noqa: E402

# Style variants as export_settings.json content (go through ExportStyle.from_dict like the app does).
# "default" is ExportStyle() itself – not resources/export_settings.json.
VARIANTS: dict[str, dict[str, Any]] = {
    "default": {},
    # bilingual: different translation font/size/colour, one line pair per slide, wider pair spacing
    "bilingual": {
        "pairs_per_slide": 1,
        "pair_spacing": 20,
        "translation": {"font": "Georgia", "size": 60, "bold": False, "italic": True, "color": "#ffd700"},
    },
    # outline/stroke around the letters
    "outline": {"outline": True, "outline_width": 4, "outline_color": "#ff0000"},
    # title slide in the lyrics text box instead of vertically centred on the slide
    "title_not_centered": {"title_center": False},
}


def style_for(variant: str) -> ExportStyle:
    return ExportStyle.from_dict(VARIANTS[variant])


def fixtures() -> list[Path]:
    return sorted(SNG_DIR.glob("*.sng"))


def golden_stem(sng: Path, variant: str) -> str:
    return f"{PREFIX}{sng.stem}__{variant}"


def export(sng: Path, variant: str) -> tuple[str, bytes]:
    """(intermediate .json text, .pro bytes) of one fixture with one style variant."""
    song = read_sng(sng)
    key = sng.relative_to(SNG_DIR).as_posix()
    name = export_name(sng, SNG_DIR, song)
    return song_to_pro(song, style_for(variant), key=key, name=name)


def expected_files() -> dict[str, bytes]:
    """Golden file name -> content, for all fixtures × variants."""
    out: dict[str, bytes] = {}
    for sng in fixtures():
        for variant in VARIANTS:
            text, data = export(sng, variant)
            stem = golden_stem(sng, variant)
            out[f"{stem}.pro"] = data
            out[f"{stem}.json"] = text.encode("utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only compare, do not write")
    args = parser.parse_args(argv)
    files = expected_files()
    existing = {p.name for p in GOLDEN_DIR.glob(f"{PREFIX}*")}
    differ = sorted(n for n, data in files.items()
                    if not (GOLDEN_DIR / n).is_file() or (GOLDEN_DIR / n).read_bytes() != data)
    stale = sorted(existing - files.keys())
    if args.check:
        for n in differ:
            print(f"differs: {n}")
        for n in stale:
            print(f"stale:   {n}")
        return 1 if differ or stale else 0
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for n in differ:
        (GOLDEN_DIR / n).write_bytes(files[n])
        print(f"wrote {n}")
    for n in stale:
        (GOLDEN_DIR / n).unlink()
        print(f"removed {n}")
    print(f"{len(files)} golden files, {len(differ)} written, {len(stale)} removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
