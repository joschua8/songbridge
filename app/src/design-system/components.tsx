/*
 * SongBridge Design System: die Bausteine aus bundle.js (Export vom 20.12.2026) als TypeScript.
 * Aussehen kommt nur aus bundle.css und tokens.css. Feste Texte gibt es hier nicht: Beschriftungen kommen
 * als Props aus der Oberfläche (i18n). Ergänzungen sind markiert.
 */
import { useId, useRef, type ButtonHTMLAttributes, type Ref, type InputHTMLAttributes, type KeyboardEvent, type ReactNode, type TextareaHTMLAttributes } from "react";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export type IconName =
  | "music" | "list" | "slides" | "sync" | "search" | "plus" | "check" | "alert" | "close" | "edit" | "text" | "media" | "settings"
  // Ergänzt für die App (gleicher Strich, 24er Raster):
  | "calendar" | "tools" | "download" | "upload" | "trash" | "arrowUp" | "arrowDown" | "arrowRight" | "refresh" | "folder" | "info" | "external";

const PATHS: Record<IconName, string> = {
  music: "M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-5 0a2.5 2.5 0 0 1 5 0M19 16a2.5 2.5 0 1 1-5 0a2.5 2.5 0 0 1 5 0",
  list: "M4 6h16M4 12h16M4 18h10",
  slides: "M4 5h16v11H4zM9 20h6",
  sync: "M5 10a7 7 0 0 1 12.5-3L20 9.5M20 4.5v5h-5M19 14a7 7 0 0 1-12.5 3L4 14.5M4 19.5v-5h5",
  search: "M17 11a6 6 0 1 1-12 0a6 6 0 0 1 12 0M15.5 15.5L20 20",
  plus: "M12 5v14M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7.5",
  alert: "M12 4L21 19.5H3zM12 10v4M12 16.8v.2",
  close: "M6 6l12 12M18 6L6 18",
  edit: "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3",
  text: "M5 7V5h14v2M12 5v14M9.5 19h5",
  media: "M8 5.5v13l11-6.5z",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M17 7a2 2 0 1 1-4 0a2 2 0 0 1 4 0M11 17a2 2 0 1 1-4 0a2 2 0 0 1 4 0",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  tools: "M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6l-2.4-.6l-.6-2.4z",
  download: "M12 4v11M7 10l5 5l5-5M5 20h14",
  upload: "M12 15V4M7 9l5-5l5 5M5 20h14",
  trash: "M5 7h14M10 7V5h4v2M7 7l1 13h8l1-13",
  arrowUp: "M12 19V5M6 11l6-6l6 6",
  arrowDown: "M12 5v14M6 13l6 6l6-6",
  arrowRight: "M5 12h14M13 6l6 6l-6 6",
  refresh: "M19 12a7 7 0 1 1-2.1-5M19 4v4h-4",
  folder: "M3 6h6l2 2h10v11H3z",
  info: "M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18zM12 11v5M12 8v.2",
  external: "M14 5h5v5M19 5l-8 8M17 14v5H5V7h5",
};

export interface IconProps { name: IconName; size?: number; /** Nur setzen, wenn das Icon allein steht. */ label?: string }
export function Icon({ name, size = 20, label }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75}
      strokeLinecap="round" strokeLinejoin="round" className="sb-icon" {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}>
      <path d={PATHS[name] ?? ""} />
    </svg>
  );
}

export interface LogoProps { /** Höhe in px; unter 32 erscheint die vereinfachte Marke. */ size?: number; wordmark?: boolean; /** Einfarbig in ink. */ mono?: boolean }
export function Logo({ size = 40, wordmark, mono }: LogoProps) {
  const small = size < 32;
  const acc = mono ? "sb-fill-ink" : "sb-fill-accent";
  const mark = (
    <svg width={size} height={size} viewBox={small ? "0 0 24 24" : "0 0 96 96"} {...(wordmark ? { "aria-hidden": true } : { role: "img", "aria-label": "SongBridge" })}>
      {small ? <rect className={acc} x={3} y={3} width={18} height={5} rx={1} /> : <rect className={acc} x={12} y={14} width={72} height={13} rx={3} />}
      <path className="sb-fill-ink" d={small
        ? "M4 10H20A1 1 0 0 1 21 11V20A1 1 0 0 1 20 21H17V20A5 5 0 0 0 7 20V21H4A1 1 0 0 1 3 20V11A1 1 0 0 1 4 10Z"
        : "M15 33H81A3 3 0 0 1 84 36V43A3 3 0 0 1 81 46H15A3 3 0 0 1 12 43V36A3 3 0 0 1 15 33ZM15 52H33.34A24 24 0 0 0 24.76 65H15A3 3 0 0 1 12 62V55A3 3 0 0 1 15 52ZM81 52H62.66A24 24 0 0 1 71.24 65H81A3 3 0 0 0 84 62V55A3 3 0 0 0 81 52ZM15 71H24V84H15A3 3 0 0 1 12 81V74A3 3 0 0 1 15 71ZM81 71H72V84H81A3 3 0 0 0 84 81V74A3 3 0 0 0 81 71Z"} />
    </svg>
  );
  if (!wordmark) return mark;
  return <span className="sb-logo" style={{ gap: size * 0.2 }}>{mark}<span className="sb-word" style={{ fontSize: size * 0.62 }}>SongBridge</span></span>;
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> { variant?: "primary" | "secondary" | "quiet" | "danger"; icon?: IconName }
export function Button({ variant = "secondary", icon, children, className, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} className={cx("sb-btn", `sb-btn-${variant}`, !children && "sb-btn-icon", className)}>
      {icon && <Icon name={icon} size={18} />}
      {children}
    </button>
  );
}

// Ergänzt: inputRef (Fokus setzen).
type FieldBase = { label: ReactNode; hint?: ReactNode; error?: ReactNode; mono?: boolean; inputRef?: Ref<HTMLInputElement & HTMLTextAreaElement> };
export type TextFieldProps = FieldBase & (
  | ({ multiline?: false } & InputHTMLAttributes<HTMLInputElement>)
  | ({ multiline: true } & TextareaHTMLAttributes<HTMLTextAreaElement>)
);
export function TextField(props: TextFieldProps) {
  const id = useId();
  const { label, hint, error, mono, multiline, inputRef, ...rest } = props;
  const described = error || hint;
  const common = {
    id, ref: inputRef, className: cx("sb-input", mono && "sb-mono", Boolean(error) && "is-error"),
    "aria-invalid": error ? true : undefined, "aria-describedby": described ? `${id}d` : undefined,
  };
  return (
    <div className="sb-field">
      <label className="sb-label" htmlFor={id}>{label}</label>
      {multiline
        ? <textarea rows={6} {...(rest as TextareaHTMLAttributes<HTMLTextAreaElement>)} {...common} />
        : <input {...(rest as InputHTMLAttributes<HTMLInputElement>)} {...common} />}
      {described && <div id={`${id}d`} className={cx("sb-hint", Boolean(error) && "is-error")}>{error && <Icon name="alert" size={16} />}{described}</div>}
    </div>
  );
}

export interface TabsProps<T extends string = string> { label: string; items: { id: T; label: ReactNode }[]; value: T; onChange?: (id: T) => void }
export function Tabs<T extends string>({ label, items, value, onChange }: TabsProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const key = (e: KeyboardEvent, i: number) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const n = (i + d + items.length) % items.length;
    onChange?.(items[n].id);
    refs.current[n]?.focus();
  };
  return (
    <div className="sb-tabs" role="tablist" aria-label={label}>
      {items.map((t, i) => {
        const on = t.id === value;
        return (
          <button key={t.id} ref={(n) => { refs.current[i] = n; }} type="button" role="tab" aria-selected={on} tabIndex={on ? 0 : -1}
            className="sb-tab" onClick={() => onChange?.(t.id)} onKeyDown={(e) => key(e, i)}>{t.label}</button>
        );
      })}
    </div>
  );
}

export type Status = "synced" | "changed" | "missing" | "live";
const STATUS_ICON: Record<Status, IconName | null> = { synced: "check", changed: "edit", missing: "alert", live: null };
/** Ergänzt: `icon` ersetzt das Standard-Icon (z. B. info für neutrale Hinweise). */
export function StatusBadge({ status, children, icon, title }: { status: Status; children: ReactNode; icon?: IconName; title?: string }) {
  const name = icon ?? STATUS_ICON[status];
  return (
    <span className={`sb-badge is-${status}`} title={title}>
      {name ? <Icon name={name} size={14} /> : <span className="sb-bar" aria-hidden />}
      {children}
    </span>
  );
}

export function SectionTag({ title, active, children }: { title?: string; active?: boolean; children: ReactNode }) {
  return <abbr className={cx("sb-tag", active && "is-active")} title={title}>{children}</abbr>;
}

const KIND_ICON = { song: "music", text: "text", media: "media" } as const;
export interface ServiceRowProps {
  time: string; kind: "song" | "text" | "media"; title: ReactNode; meta?: ReactNode; sections?: string[];
  status?: Status; statusText?: ReactNode; live?: boolean; selected?: boolean; onSelect?: () => void;
}
export function ServiceRow({ time, kind, title, meta, sections, status, statusText, live, selected, onSelect }: ServiceRowProps) {
  return (
    <button type="button" className={cx("sb-row", live && "is-live", selected && "is-selected")} aria-pressed={Boolean(selected)} onClick={onSelect}>
      <span className="sb-row-time">{time}</span>
      <Icon name={KIND_ICON[kind] ?? "text"} size={18} />
      <span className="sb-row-main"><span className="sb-row-title">{title}</span>{meta && <span className="sb-row-meta">{meta}</span>}</span>
      {sections && <span className="sb-row-tags">{sections.map((s, i) => <SectionTag key={i}>{s}</SectionTag>)}</span>}
      <span className="sb-row-status">{(live || status) && <StatusBadge status={live ? "live" : status!}>{statusText}</StatusBadge>}</span>
    </button>
  );
}

export interface SlideCardProps { text: string; translation?: string; section?: string; sectionTitle?: string; live?: boolean; size?: "small" | "large"; onSelect?: () => void }
export function SlideCard({ text, translation, section, sectionTitle, live, size, onSelect }: SlideCardProps) {
  return (
    <button type="button" className={cx("sb-slide", live && "is-live", size === "large" && "is-large")} aria-pressed={Boolean(live)} onClick={onSelect}>
      <span className="sb-stage"><span className="sb-lyric">{text}</span>{translation && <span className="sb-lyric-2">{translation}</span>}</span>
      <span className="sb-slide-foot">{section && <SectionTag title={sectionTitle} active={live}>{section}</SectionTag>}<span>{sectionTitle}</span></span>
    </button>
  );
}

export interface ConnectionEnd { name: string; connected: boolean; detail: ReactNode }
export function ConnectionBar({ source, target, label, onClick, title }: { source: ConnectionEnd; target: ConnectionEnd; label: string; onClick?: () => void; title?: string }) {
  const end = (e: ConnectionEnd) => (
    <div className="sb-end">
      <span className="sb-row-title">{e.name}</span>
      <span className={cx("sb-end-state", !e.connected && "is-off")}><Icon name={e.connected ? "check" : "alert"} size={14} />{e.detail}</span>
    </div>
  );
  const body = (
    <>
      {end(source)}
      <span className={cx("sb-line", !source.connected && "is-off")} aria-hidden />
      <Logo size={40} />
      <span className={cx("sb-line", !target.connected && "is-off")} aria-hidden />
      {end(target)}
    </>
  );
  // Ergänzt: ein Klick führt zu den Einstellungen (02-design.md).
  return onClick
    ? <button type="button" className="sb-conn sb-conn-btn" aria-label={label} title={title} onClick={onClick}>{body}</button>
    : <section className="sb-conn" aria-label={label}>{body}</section>;
}

export interface SidebarItem {
  id: string; label: string; icon: IconName;
  /** Ergänzt: Zähler oder Punkt rechts. */ extra?: ReactNode;
  /** "foot": unten über dem Fußbereich. Sonst die Überschrift der Gruppe, in der der Eintrag steht. */ group?: string;
}
export function Sidebar({ items, value, onChange, footer, status, label }: {
  items: SidebarItem[]; value: string; onChange?: (id: string) => void; footer?: ReactNode; status?: ReactNode; label: string;
}) {
  const item = (i: SidebarItem) => (
    <li key={i.id}>
      <button type="button" className="sb-nav" data-nav={i.id} title={i.label} aria-current={i.id === value ? "page" : undefined} onClick={() => onChange?.(i.id)}>
        <Icon name={i.icon} size={18} /><span className="sb-nav-label">{i.label}</span>{i.extra}
      </button>
    </li>
  );
  const groups: [string, SidebarItem[]][] = [];
  for (const i of items.filter((x) => x.group !== "foot")) {
    const g = i.group ?? "";
    const last = groups[groups.length - 1];
    if (last && last[0] === g) last[1].push(i); else groups.push([g, [i]]);
  }
  const foot = items.filter((i) => i.group === "foot");
  return (
    <nav className="sb-side" aria-label={label}>
      <div className="sb-side-logo"><Logo size={28} wordmark /></div>
      <div className="sb-side-groups">
        {groups.map(([g, list], n) => (
          <div key={n} className="sb-side-group">
            {g && <span className="sb-side-eyebrow">{g}</span>}
            <ul>{list.map(item)}</ul>
          </div>
        ))}
      </div>
      <div className="sb-side-foot">
        {status}
        {foot.length > 0 && <ul>{foot.map(item)}</ul>}
        {footer}
      </div>
    </nav>
  );
}
