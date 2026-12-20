// Kleine Bausteine, die mehrere Ansichten nutzen.
import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { SectionTag, StatusBadge } from "../../design-system/components";
import { Tag } from "../../ui";
import type { Section, Song } from "../api/types";

/** eigenes Lied (Freitext/Upload, löschbar) bzw. bearbeitetes ChurchTools-Lied. */
export function SongBadge({ song }: { song: Pick<Song, "manual" | "edited"> }) {
  const { t } = useTranslation();
  if (song.manual) return <Tag icon="edit">{t("song.manual")}</Tag>;
  if (song.edited) return <StatusBadge status="changed" title={t("song.editedHint")}>{t("song.edited")}</StatusBadge>;
  return null;
}

/** Suchbegriffe markieren. */
export function Highlight({ text, query }: { text: string; query: string }) {
  const words = query.trim().split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return <>{text}</>;
  const re = new RegExp(`(${words.join("|")})`, "gi");
  return <>{text.split(re).map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : <Fragment key={i}>{part}</Fragment>))}</>;
}

/** Kürzel für einen Abschnittsnamen: Strophe 1 -> V1, Refrain -> R, Bridge -> B … */
export function sectionShort(label: string): string {
  const m = label.match(/^\s*([^\d\s]+)[\s.]*(\d*)/u);
  if (!m) return label.slice(0, 2);
  const word = m[1].toLowerCase();
  const map: [RegExp, string][] = [
    [/^(strophe|verse|vers)/, "V"], [/^(refrain|chorus)/, "R"], [/^(pre-?chorus|pre-?refrain)/, "P"], [/^bridge/, "B"],
    [/^intro/, "I"], [/^(outro|ending|schluss)/, "O"], [/^(zwischenspiel|interlude|instrumental)/, "Z"], [/^tag/, "T"],
  ];
  const hit = map.find(([re]) => re.test(word));
  return (hit ? hit[1] : m[1].slice(0, 2)) + m[2];
}

/** Liedtext nach Abschnitten. Übersetzungszeilen (2., 4. … Zeile bei zwei Sprachen) kursiv. */
export function Sections({ sections, langCount = 1, query = "", emptyLine }: { sections: Section[]; langCount?: number; query?: string; emptyLine?: string }) {
  return (
    <div className="sections">
      {sections.map((sec, si) => {
        let n = 0;
        const lines = sec.lines.length ? sec.lines : emptyLine ? [emptyLine] : [];
        return (
          <div key={si} className="lyric-section">
            <div className="head"><SectionTag title={sec.label}>{sectionShort(sec.label)}</SectionTag>{sec.label}</div>
            <p>
              {lines.map((l, i) => {
                const node: ReactNode = !l.trim() ? "" : langCount > 1 && n++ % langCount
                  ? <span className="alt"><Highlight text={l} query={query} /></span> : <Highlight text={l} query={query} />;
                return <Fragment key={i}>{node}{i < lines.length - 1 ? "\n" : ""}</Fragment>;
              })}
            </p>
          </div>
        );
      })}
    </div>
  );
}

export const errText = (err: unknown) => (err instanceof Error ? err.message : String(err));
