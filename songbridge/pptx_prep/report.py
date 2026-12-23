"""Bericht (Deutsch) für Konsole, Textdatei und Oberfläche.

Bewusst kurz: oben nur, was man auf den Folien sehen könnte und deshalb prüfen sollte; darunter eine knappe
Zusammenfassung, was automatisch erledigt wurde. Kleinkram (leicht vergrößerte Felder, 98 % Schrift …) fehlt.
"""

from __future__ import annotations

import re

STRONG_SHRINK = 0.8          # erst darunter ist eine Verkleinerung „sichtbar“ und wird gemeldet


def _pct(v: float) -> str:
    return f"{round(v * 100)} %"


def _slides(labels) -> str:
    """[2, 3, 4, 7] -> „Folie 2–4, 7“ (Labels wie „8 (Original 7, …)“ werden auf die Nummer gekürzt)."""
    nums = sorted({int(str(x).split()[0]) for x in labels})
    if not nums:
        return ""
    parts, start, prev = [], nums[0], nums[0]
    for n in nums[1:] + [None]:
        if n is not None and n == prev + 1:
            prev = n
            continue
        parts.append(str(start) if start == prev else f"{start}–{prev}")
        if n is not None:
            start = prev = n
    return ("Folie " if len(nums) == 1 else "Folien ") + ", ".join(parts)


def _group(pairs) -> dict[str, list]:
    out: dict[str, list] = {}
    for key, label in pairs:
        out.setdefault(key, []).append(label)
    return out


def format_report(r) -> str:
    out: list[str] = []
    w = out.append
    w(f"ProPresenter-Vorbereitung: {r.target.name}")
    hidden = sum(1 for s in r.slides if s.hidden)
    w(f"{len(r.slides)} Folien" + (f" ({hidden} ausgeblendet)" if hidden else "")
      + f", Hintergrund gerendert mit {r.renderer or '–'}. Original unverändert.")
    if r.renderer_note:
        w(f"Hinweis: {r.renderer_note}")
    w("")

    # ------------------------------------------------------------------ bitte prüfen
    check: list[str] = []
    for f in r.missing:
        check.append(f"Schrift „{f['name']}“ fehlt auf diesem Computer und ist durch „{f['replacement']}“ ersetzt "
                     f"({_slides(f['slides'])}).")
    if r.missing:
        check.append("ProPresenter meldet ersetzte Schriften nicht. Soll es wie im Original aussehen: Schrift "
                     "installieren und die PowerPoint neu vorbereiten.")
    inside = [f"„{f['name']}“" for f in r.missing if f.get("installable")]
    if inside:
        check.append(f"In der PowerPoint enthalten und in SongBridge per Knopf installierbar: {', '.join(inside)}.")
    for (old, new), slides in r.faces.items():
        check.append(f"Schriftschnitt „{old}“ fehlt auf diesem Computer, stattdessen steht dort „{new}“ "
                     f"({_slides(slides)}).")
    for line in r.general:
        check.append(line)
    not_fit = [(n, s.label) for s in r.slides for n, _f, ok in s.shrunk if not ok]
    for name, labels in _group(not_fit).items():
        check.append(f"{_slides(labels)}: Text in „{name}“ passt auch verkleinert nicht sicher ins Feld.")
    strong = {s.label: min(f for _n, f, ok in s.shrunk if ok) for s in r.slides if any(ok for _n, _f, ok in s.shrunk)}
    strong = {label: f for label, f in strong.items() if f < STRONG_SHRINK}
    if strong:
        check.append(f"{_slides(strong)}: Schrift deutlich verkleinert (bis auf {_pct(min(strong.values()))}), damit "
                     "der Text ins Feld passt.")
    effects, effect_slides, stacked, other_w = [], [], [], []
    for s in r.slides:
        for line in s.warnings:
            if line.startswith("Python-Renderer: "):
                m = re.search(r"„([^“]+)“", line)
                if m and m.group(1) not in effects:
                    effects.append(m.group(1))
                effect_slides.append(s.label)
            elif "ist jetzt im Hintergrund" in line:
                stacked.append(s.label)
            else:
                other_w.append((line, s.label))
    for line, labels in _group(other_w).items():
        check.append(f"{_slides(labels)}: {line}")
    if stacked:
        check.append(f"{_slides(stacked)}: eine Grafik lag über dem Text und liegt jetzt dahinter.")
    if effect_slides:
        check.append(f"Der eingebaute Renderer bildet {', '.join(effects) or 'einige Effekte'} nur ungefähr nach "
                     f"({_slides(effect_slides)}); mit PowerPoint gerendert wäre es exakt.")
    for orig, _first, _count, ignored, _d in r.splits:
        if ignored:
            check.append(f"Original-Folie {orig}: {ignored} Hervorhebungs-/Pfad-Animation(en) gehen als Standbild "
                         "verloren.")
    w("Bitte prüfen")
    w("-" * 40)
    for line in check:
        w(f"  • {line}")
    if not check:
        w("  Nichts – alles automatisch erledigt.")
    w("")

    # ------------------------------------------------------------------ erledigt
    w("Erledigt")
    w("-" * 40)
    replaced = [f for f in r.fonts if not f["installed"]]
    if replaced:
        w("  • Schriften ersetzt: " + ", ".join(f"{f['name']} → {f['replacement']}" for f in replaced))
    bg = sum(1 for s in r.slides if s.bg_image)
    if bg:
        w(f"  • {bg} Folie(n): Grafiken und Hintergrund zu einem Bild zusammengefasst, Text bleibt bearbeitbar.")
    fitted = sum(len(s.shrunk) + len(s.resized) for s in r.slides)
    if fitted:
        w(f"  • {fitted}× Text eingepasst (Feld vergrößert oder Schrift leicht verkleinert, mit Reserve für "
          "ProPresenter).")
    for orig, first, count, _ig, _d in r.splits:
        w(f"  • Animation auf Original-Folie {orig} in {count} Folien aufgeteilt (jetzt Folie {first}–{first + count - 1}),"
          " eine je Klick.")
    removed = sum(s.animation_removed for s in r.slides)
    if removed:
        w(f"  • {removed} Animation(en) entfernt, weil das animierte Element jetzt im Hintergrundbild ist.")
    if not (replaced or bg or fitted or r.splits or removed):
        w("  • Keine Änderungen nötig.")
    return "\n".join(out) + "\n"


def short_lines(r) -> list[str]:
    """Nur die „Bitte prüfen“-Punkte (z. B. für Hinweise im Ablaufplan)."""
    text = format_report(r)
    block = text.split("Bitte prüfen", 1)[1].split("Erledigt", 1)[0]
    return [m.group(1) for m in re.finditer(r"•\s+(.*)", block)]
