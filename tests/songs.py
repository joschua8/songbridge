"""Hilfen für die Lied-Tests: selbst geschriebene Lieder bauen und fertige .pro-Dateien unabhängig auslesen.

Das Repo ist öffentlich – hier stehen nur selbst geschriebene Texte, nie echte (urheberrechtlich geschützte) Lieder.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from songbridge.propresenter import export, sync
from songbridge.songs.sng import parse_sng

import presentation_pb2


def sng(title: str, sections: list[tuple[str, list[str]]], order: str = "", **headers) -> str:
    """.sng-Text wie aus SongBeamer."""
    head = {"LangCount": "1", "Title": title, **headers}
    if order:
        head["VerseOrder"] = order
    out = [f"#{k}={v}" for k, v in head.items()]
    for label, lines in sections:
        out += ["---", label, *lines]
    return "\r\n".join(out) + "\r\n"


def write_pro(path: Path, text: str, style: export.ExportStyle | None = None) -> Path:
    """.sng-Text wie die App nach .pro umwandeln und unter path ablegen."""
    _, data = export.song_to_pro(parse_sng(text), style or export.ExportStyle(), key=path.stem, name=path.stem)
    path.write_bytes(data)
    return path


@dataclass
class ProGroup:
    name: str
    slides: list[list[tuple[str, str]]] = field(default_factory=list)   # je Folie (Art, Zeile), Art main | trans

    @property
    def lines(self) -> list[str]:
        return [text for slide in self.slides for _, text in slide]


@dataclass
class Pro:
    name: str
    groups: dict[str, ProGroup]
    arrangement: list[str]
    ccli: object


_PARAGRAPH_FONT = re.compile(r"\\f(\d+)[\\ ]")


def _paragraphs(rtf: str) -> list[tuple[str, str]]:
    """Absätze eines Textfelds mit ihrer Schrift: f2 ist im Export die Übersetzungsschrift."""
    out = []
    head, *paras = rtf.split("\\pard")
    for para in paras:
        text = sync.rtf_to_text("{\\pard" + para).replace("\u00a0", " ").strip()
        font = _PARAGRAPH_FONT.search(para)
        if text:
            out.append(("trans" if font and font.group(1) == "2" else "main", text))
    return out


def read_pro(data: bytes) -> Pro:
    """.pro lesen, wie ProPresenter sie abspielt: Arrangement -> Gruppen -> Folien -> Text."""
    pres = presentation_pb2.Presentation()
    pres.ParseFromString(data)
    cues = {c.uuid.string: c for c in pres.cues}
    names, groups = {}, {}
    for cg in pres.cue_groups:
        g = ProGroup(cg.group.name)
        while g.name in groups:                             # gleichnamige Gruppen nicht überschreiben
            g.name += " (doppelt)"
        for cid in cg.cue_identifiers:
            slide: list[tuple[str, str]] = []
            for action in cues[cid.string].actions:         # KeyError = Gruppe verweist auf fehlende Folie
                for el in action.slide.presentation.base_slide.elements:
                    slide += _paragraphs(el.element.text.rtf_data.decode("latin-1"))
            g.slides.append(slide)
        groups[g.name] = g
        names[cg.group.uuid.string] = g.name
    arr = next(a for a in pres.arrangements if a.uuid.string == pres.selected_arrangement.string)
    return Pro(pres.name, groups, [names[g.string] for g in arr.group_identifiers], pres.ccli)
