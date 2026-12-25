"""Hintergrund-Renderer: PowerPoint (COM über PowerShell, Windows), LibreOffice, reines Python (Pillow).

Alle bekommen dieselbe „Nur-Hintergrund“-Kopie der Präsentation (Text entfernt) und liefern je Folie ein Bild.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from .ooxml import Package, SlideChain
from .render import Renderer

_PS = r"""
$ErrorActionPreference = 'Stop'
$pp = New-Object -ComObject PowerPoint.Application
try {
  # ReadOnly, Untitled, WithWindow=false
  $p = $pp.Presentations.Open($env:SB_SRC, $true, $false, $false)
  try {
    foreach ($n in ($env:SB_SLIDES -split ',')) {
      $p.Slides.Item([int]$n).Export((Join-Path $env:SB_OUT "$n.png"), 'PNG', [int]$env:SB_W, [int]$env:SB_H)
    }
  } finally { $p.Close() }
} finally { if ($pp.Presentations.Count -eq 0) { $pp.Quit() } }
"""


def powerpoint_available() -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg  # noqa: F401
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application"):
            return True
    except OSError:
        return False
    except ImportError:
        return False


def render_powerpoint(pptx: Path, numbers: list[int], w: int, h: int) -> dict[int, Image.Image]:
    """Folien (1-basiert) per PowerPoint als PNG exportieren – am originalgetreuesten."""
    with tempfile.TemporaryDirectory(prefix="sb-pp-") as out:
        env = {**os.environ, "SB_SRC": str(Path(pptx).resolve()), "SB_OUT": out, "SB_W": str(w), "SB_H": str(h),
               "SB_SLIDES": ",".join(str(n) for n in numbers)}
        try:
            res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS],
                                 capture_output=True, text=True, timeout=600, env=env,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"PowerPoint nicht erreichbar: {exc}") from exc
        if res.returncode != 0:
            raise RuntimeError(f"PowerPoint-Export fehlgeschlagen: {(res.stderr or res.stdout).strip()[:300]}")
        out_imgs = {}
        for n in numbers:
            p = Path(out) / f"{n}.png"
            if not p.exists():
                raise RuntimeError(f"PowerPoint hat Folie {n} nicht exportiert")
            with Image.open(p) as im:
                out_imgs[n] = im.convert("RGB").resize((w, h), Image.LANCZOS) if im.size != (w, h) \
                    else im.convert("RGB")
        return out_imgs


def find_soffice() -> str | None:
    """LibreOffice suchen (wie propresenter.playlist.find_soffice, ohne dessen Protobuf-Abhängigkeiten)."""
    import shutil
    for cand in (shutil.which("soffice"), "/Applications/LibreOffice.app/Contents/MacOS/soffice",
                 r"C:\Program Files\LibreOffice\program\soffice.exe"):
        if cand and Path(cand).exists():
            return cand
    return None


def render_libreoffice(pptx: Path, numbers: list[int], w: int, h: int, env: dict | None = None) -> dict[int, Image.Image]:
    """Über LibreOffice nach PDF und mit PyMuPDF in Bilder (alle Folien müssen sichtbar sein)."""
    soffice = find_soffice()
    if not soffice:
        raise RuntimeError("LibreOffice nicht gefunden")
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("PyMuPDF fehlt") from exc
    with tempfile.TemporaryDirectory(prefix="sb-lo-") as out:
        profile = (Path(out) / "profile").resolve().as_uri()
        res = subprocess.run([soffice, f"-env:UserInstallation={profile}", "--headless", "--norestore",
                              "--convert-to", "pdf", "--outdir", out, str(pptx)],
                             capture_output=True, text=True, timeout=600, env=env)
        pdf = Path(out) / (Path(pptx).stem + ".pdf")
        if res.returncode != 0 or not pdf.exists():
            raise RuntimeError(f"LibreOffice konnte nicht umwandeln: {(res.stderr or res.stdout).strip()[:200]}")
        imgs = {}
        with pymupdf.open(pdf) as doc:
            for n in numbers:
                if n - 1 >= len(doc):
                    raise RuntimeError(f"LibreOffice hat Folie {n} nicht ausgegeben")
                page = doc[n - 1]
                pix = page.get_pixmap(matrix=pymupdf.Matrix(w / page.rect.width, h / page.rect.height), alpha=False)
                imgs[n] = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).resize((w, h))
        return imgs


def render_python(pkg: Package, slides: list[str], numbers: list[int], w: int, h: int,
                  warnings: dict[int, list[str]], unrendered: dict[int, set[str]] | None = None
                  ) -> dict[int, Image.Image]:
    imgs = {}
    for part, n in zip(slides, numbers):
        r = Renderer(pkg, SlideChain.of(pkg, part, n), w, h)
        imgs[n] = r.render().convert("RGB")
        if r.warnings:
            warnings.setdefault(n, []).extend(r.warnings)
        if unrendered is not None and r.unrendered:
            unrendered[n] = set(r.unrendered)
    return imgs
