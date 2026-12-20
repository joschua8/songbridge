"""Kommandozeile: python -m songbridge.pptx_prep Datei.pptx [--renderer python] [--font-dir …] [--config …]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .process import Options, output_path, prepare


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m songbridge.pptx_prep",
                                 description="PowerPoint für den ProPresenter-Import vorbereiten.")
    ap.add_argument("pptx", nargs="+", help=".pptx-Datei(en)")
    ap.add_argument("-o", "--output", help="Zieldatei (nur bei einer Eingabedatei)")
    ap.add_argument("--renderer", choices=["auto", "powerpoint", "libreoffice", "python"])
    ap.add_argument("--font-dir", action="append", dest="font_dirs",
                    help="Schriftordner des ProPresenter-PCs (mehrfach möglich), z. B. zum Testen auf dem Mac")
    ap.add_argument("--config", help="Einstellungen (JSON oder YAML)")
    ap.add_argument("--min-scale", type=float, dest="min_font_scale", help="Untergrenze Verkleinerung (0.7 = 70 %%)")
    args = ap.parse_args(argv)
    opts = Options.load(Path(args.config) if args.config else None, renderer=args.renderer,
                        font_dirs=args.font_dirs, min_font_scale=args.min_font_scale)
    if args.output and len(args.pptx) > 1:
        ap.error("--output geht nur mit einer Datei")
    rc = 0
    for f in args.pptx:
        src = Path(f)
        dst = Path(args.output) if args.output else output_path(src, opts)
        try:
            rep = prepare(src, dst, opts, log=lambda m: print(m, file=sys.stderr))
        except Exception as exc:  # noqa: BLE001 – Kommandozeile: verständliche Meldung statt Traceback
            print(f"{src.name}: Fehler – {exc}", file=sys.stderr)
            rc = 1
            continue
        text = rep.text()
        dst.with_name(dst.stem + "_bericht.txt").write_text(text, encoding="utf-8")
        print(text)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
