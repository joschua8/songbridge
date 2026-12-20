"""Bericht (Deutsch) für Konsole und Textdatei."""

from __future__ import annotations


def _pct(v: float) -> str:
    return f"{round(v * 100)} %"


def format_report(r) -> str:
    out: list[str] = []
    w = out.append
    w("ProPresenter-Vorbereitung – Bericht")
    w("=" * 40)
    w(f"Original:  {r.source.name} (unverändert)")
    w(f"Ergebnis:  {r.target.name}")
    w(f"Folien:    {len(r.slides)} ({sum(1 for s in r.slides if s.hidden)} ausgeblendet)")
    w(f"Hintergrund gerendert mit: {r.renderer or '–'}")
    if r.renderer_note:
        w(f"  Hinweis: {r.renderer_note}")
    w("")

    w("1. Schriften")
    w("-" * 40)
    missing = [f for f in r.fonts if not f["installed"]]
    for f in r.fonts:
        if f["installed"]:
            w(f"  ✓ {f['name']} ({f['count']}×) – installiert")
    for f in missing:
        w(f"  → {f['name']} ({f['count']}×) fehlt – ersetzt durch „{f['replacement']}“ ({f['reason']})")
    if not r.fonts:
        w("  Keine Schriften gefunden.")
    shrunk = [(s.label, n, f, ok) for s in r.slides for n, f, ok in s.shrunk]
    if shrunk:
        w("")
        w("  Schriftgröße verkleinert, damit der Text sicher (mit Reserve für ProPresenter) ins Feld passt:")
        for num, name, f, ok in shrunk:
            w(f"    Folie {num}, „{name}“: auf {_pct(f)}" + ("" if ok else " – passt trotzdem nicht ganz (Untergrenze)"))
    resized = [(s.label, n) for s in r.slides for n in s.resized]
    if resized:
        w("")
        w("  Textfeld vergrößert (Text braucht mehr Platz, als im Feld angegeben ist):")
        for num, name in resized:
            w(f"    Folie {num}, „{name}“")
    auto = [(s.label, n, fs, lr) for s in r.slides for n, fs, lr in s.autofit]
    if auto:
        w("")
        w("  „Text bei Überlauf verkleinern“ fest eingerechnet:")
        for num, name, fs, lr in auto:
            extra = f", Zeilenabstand −{_pct(lr)}" if lr else ""
            w(f"    Folie {num}, „{name}“: Schrift {_pct(fs)}{extra}")
    w("")

    w("2. Folien")
    w("-" * 40)
    for s in r.slides:
        tag = " (ausgeblendet)" if s.hidden else ""
        if s.bg_image:
            parts = []
            if s.merged:
                parts.append(f"{len(s.merged)} Element(e) zum Hintergrundbild zusammengefasst ({', '.join(s.merged)})")
            if s.fills_moved:
                parts.append(f"Füllung/Rahmen von {', '.join(s.fills_moved)} ins Bild übernommen")
            if not parts:
                parts.append("Folienhintergrund (Verlauf/Bild/Master-Grafik) als Bild übernommen")
            w(f"  Folie {s.label}{tag}: " + "; ".join(parts))
        else:
            w(f"  Folie {s.label}{tag}: nur Text auf einfarbigem Hintergrund – kein Bild nötig"
              + (" (Hintergrundfarbe fest eingetragen)" if s.bg_fixed else ""))
        if s.removed_empty:
            w(f"      {s.removed_empty} leere(r) Platzhalter entfernt")
        if s.kept_other:
            w(f"      bleibt als eigenes Element: {', '.join(s.kept_other)}")
    w("")

    w("3. Animationen")
    w("-" * 40)
    for orig, first, count, ignored, desc in r.splits:
        line = (f"  Original-Folie {orig} ({desc}) in {count} Folien aufgeteilt (jetzt Folie {first}–{first + count - 1}): "
                "eine Folie je Klick, jeweils mit den bis dahin erschienenen Elementen")
        if ignored:
            line += f"; {ignored} Hervorhebungs-/Pfad-Effekt(e) lassen sich als Standbild nicht darstellen und entfallen"
        w(line)
    anim = [s for s in r.slides if s.animation]
    for s in anim:
        line = f"  Folie {s.label}: {s.animation}"
        if s.animation_removed:
            line += f" – {s.animation_removed} Effekt(e) entfernt, weil das animierte Element jetzt im Hintergrund ist"
        w(line)
    if not anim and not r.splits:
        w("  Keine Animationen.")
    w("")

    w("4. Warnungen")
    w("-" * 40)
    any_w = False
    for line in r.general:
        w(f"  • {line}")
        any_w = True
    for s in r.slides:
        for line in s.warnings:
            w(f"  • Folie {s.label}: {line}")
            any_w = True
    for num, name, f, ok in shrunk:
        if not ok:
            w(f"  • Folie {num}: Text in „{name}“ passt auch bei {_pct(f)} nicht sicher ins Feld – bitte prüfen.")
            any_w = True
    if not any_w:
        w("  Keine.")
    return "\n".join(out) + "\n"
