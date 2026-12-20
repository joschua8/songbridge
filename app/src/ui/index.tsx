/*
 * Ergänzte Bausteine im Stil des Design Systems (02-design.md): nur Tokens, radius-md, 40 px hoch, `control` als
 * Rahmen, keine Schatten. Getrennt vom Design-System-Ordner, damit ein neuer Export sie nicht überschreibt.
 */
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode, type SelectHTMLAttributes } from "react";
import { Button, Icon, type ButtonProps, type IconName } from "../design-system/components";
import "./ui.css";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

// ------------------------------------------------------------------ Formular

export function Checkbox({ checked, onChange, label, disabled, title, className }: {
  checked: boolean; onChange: (on: boolean) => void; label: ReactNode; disabled?: boolean; title?: string; className?: string;
}) {
  return (
    <label className={cx("ui-check", disabled && "is-disabled", className)} title={title}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="ui-check-box" aria-hidden><Icon name="check" size={14} /></span>
      <span className="ui-check-label">{label}</span>
    </label>
  );
}

export function Switch({ checked, onChange, label, disabled, hint }: { checked: boolean; onChange: (on: boolean) => void; label: ReactNode; disabled?: boolean; hint?: ReactNode }) {
  return (
    <label className={cx("ui-switch", disabled && "is-disabled")}>
      <input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="ui-switch-track" aria-hidden><span className="ui-switch-thumb" /></span>
      <span className="ui-check-label">{label}{hint && <span className="ui-hint-inline">{hint}</span>}</span>
    </label>
  );
}

export function Select({ label, hint, className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { label?: ReactNode; hint?: ReactNode }) {
  const id = useId();
  const select = <select id={id} className={cx("ui-select", className)} {...rest}>{children}</select>;
  if (!label) return select;
  return (
    <div className="sb-field">
      <label className="sb-label" htmlFor={id}>{label}</label>
      {select}
      {hint && <div className="sb-hint">{hint}</div>}
    </div>
  );
}

/** Auswahl aus wenigen Werten (Ausrichtung, Folienumbruch …): Radiogruppe im Aussehen der Tabs. */
export function Segmented<T extends string>({ label, items, value, onChange, disabled }: {
  label: string; items: { id: T; label: ReactNode; title?: string }[]; value: T; onChange: (v: T) => void; disabled?: boolean;
}) {
  return (
    <div className="sb-tabs ui-seg" role="radiogroup" aria-label={label}>
      {items.map((it) => (
        <button key={it.id} type="button" role="radio" aria-checked={it.id === value} title={it.title} disabled={disabled}
          className="sb-tab" onClick={() => onChange(it.id)}>{it.label}</button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ Rückmeldung

export type NoticeKind = "ok" | "warn" | "error" | "info";
const NOTICE_ICON: Record<NoticeKind, IconName> = { ok: "check", warn: "alert", error: "alert", info: "info" };
export function Notice({ kind = "info", children, action }: { kind?: NoticeKind; children: ReactNode; action?: ReactNode }) {
  return (
    <div className={`ui-notice is-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <Icon name={NOTICE_ICON[kind]} size={18} />
      <div className="ui-notice-body">{children}</div>
      {action && <div className="ui-notice-action">{action}</div>}
    </div>
  );
}

export function Progress({ value, label }: { value: number; label: string }) {
  const v = Math.max(0, Math.min(100, Math.round(value)));
  return (
    <div className="ui-progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={v}>
      <div style={{ width: `${v}%` }} />
    </div>
  );
}

export function Spinner({ children }: { children: ReactNode }) {
  return <div className="ui-spinner" role="status"><span aria-hidden className="ui-spin" />{children}</div>;
}

export function EmptyState({ icon = "info", title, children, action }: { icon?: IconName; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="ui-empty">
      <Icon name={icon} size={28} />
      <b>{title}</b>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

/** Kennzahl, die zugleich als Filter dient (Synchronisieren). */
export function StatTile({ value, label, tone, active, onClick }: { value: number; label: ReactNode; tone?: "ok" | "warn" | "danger" | "info"; active?: boolean; onClick?: () => void }) {
  const body = <><b>{value}</b><span>{label}</span></>;
  return onClick
    ? <button type="button" className={cx("ui-stat", tone && `is-${tone}`, active && "is-active")} aria-pressed={Boolean(active)} onClick={onClick}>{body}</button>
    : <div className={cx("ui-stat", tone && `is-${tone}`)}>{body}</div>;
}

// ------------------------------------------------------------------ Bestätigen

/**
 * Knopf für Aktionen, die sich nicht rückgängig machen lassen: der erste Klick fragt nach („Wirklich löschen?“),
 * der zweite innerhalb von `timeout` ms führt aus.
 */
export function ConfirmButton({ confirm, onConfirm, timeout = 4000, children, ...rest }: Omit<ButtonProps, "onClick"> & { confirm: ReactNode; onConfirm: () => void; timeout?: number }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), timeout);
    return () => clearTimeout(t);
  }, [armed, timeout]);
  return (
    <Button {...rest} className={cx(rest.className, armed && "is-armed")} onClick={() => {
      if (!armed) return setArmed(true);
      setArmed(false);
      onConfirm();
    }}>{armed ? confirm : children}</Button>
  );
}

// ------------------------------------------------------------------ Dialog

export function Dialog({ title, open, onClose, children, actions, closeLabel, wide }: {
  title: ReactNode; open: boolean; onClose: () => void; children: ReactNode; actions?: ReactNode; closeLabel: string; wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>("button, input, select, textarea, [tabindex]")?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key !== "Tab" || !ref.current) return;
      const f = [...ref.current.querySelectorAll<HTMLElement>("button:not(:disabled), input, select, textarea, a[href]")];
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); prev?.focus(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="ui-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className={cx("ui-dialog", wide && "is-wide")} role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="ui-dialog-head">
          <h2 id={titleId}>{title}</h2>
          <Button variant="quiet" icon="close" aria-label={closeLabel} title={closeLabel} onClick={onClose} />
        </div>
        <div className="ui-dialog-body">{children}</div>
        {actions && <div className="ui-dialog-actions">{actions}</div>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Toasts

interface ToastItem { id: number; kind: NoticeKind; text: ReactNode }
const ToastCtx = createContext<(kind: NoticeKind, text: ReactNode) => void>(() => undefined);
export const useToast = () => useContext(ToastCtx);

/** Kurze Meldungen unten rechts (über dem Update-Hinweis). Verschwinden nach 6 s. */
export function ToastProvider({ children, region }: { children: ReactNode; region: string }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const n = useRef(0);
  const push = useCallback((kind: NoticeKind, text: ReactNode) => {
    const id = ++n.current;
    setItems((xs) => [...xs, { id, kind, text }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), 6000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="ui-toasts" aria-label={region} aria-live="polite">
        {items.map((t) => <div key={t.id} className="ui-toast"><Notice kind={t.kind}>{t.text}</Notice></div>)}
      </div>
    </ToastCtx.Provider>
  );
}

// ------------------------------------------------------------------ Dateiablage

export function Dropzone({ accept, multiple, onFiles, children, disabled }: { accept: string; multiple?: boolean; onFiles: (files: File[]) => void; children: ReactNode; disabled?: boolean }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <label className={cx("ui-drop", over && "is-over", disabled && "is-disabled")}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragEnter={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const files = [...e.dataTransfer.files];
        if (files.length && !disabled) onFiles(multiple ? files : files.slice(0, 1));
      }}>
      <input ref={input} type="file" accept={accept} multiple={multiple} disabled={disabled} className="ui-visually-hidden"
        onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          if (files.length) onFiles(files);
          e.target.value = "";
        }} />
      <Icon name="upload" size={20} />
      <span>{children}</span>
    </label>
  );
}

// ------------------------------------------------------------------ Diff

/** Wortweise markieren, was sich zwischen a und b geändert hat. -> [Teile links, Teile rechts], `mark` = geändert. */
export function wordDiff(a: string, b: string): [{ text: string; mark: boolean }[], { text: string; mark: boolean }[]] {
  const A = a.split(/(\s+)/), B = b.split(/(\s+)/);
  const n = A.length, m = B.length;
  const L = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const l: { text: string; mark: boolean }[] = [], r: { text: string; mark: boolean }[] = [];
  let i = 0, j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && A[i] === B[j]) { l.push({ text: A[i++], mark: false }); r.push({ text: B[j++], mark: false }); }
    else if (j < m && (i >= n || L[i][j + 1] >= L[i + 1][j])) r.push({ text: B[j++], mark: true });
    else l.push({ text: A[i++], mark: true });
  }
  return [l, r];
}

export function Marked({ parts }: { parts: { text: string; mark: boolean }[] }) {
  return <>{parts.map((p, i) => (p.mark ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}</>;
}

/** Zwei Spalten „nur links / nur rechts“ (Abgleich mit ProPresenter). */
export function TwoColumnDiff({ left, right, leftTitle, rightTitle }: { left: string[]; right: string[]; leftTitle: ReactNode; rightTitle: ReactNode }) {
  return (
    <div className="ui-diff2">
      <div><b>{leftTitle}</b>{left.length ? left.map((x, i) => <div key={i} className="is-del">{x}</div>) : <div>–</div>}</div>
      <div><b>{rightTitle}</b>{right.length ? right.map((x, i) => <div key={i} className="is-add">{x}</div>) : <div>–</div>}</div>
    </div>
  );
}

export { Button };

/** Neutrales Etikett (Arrangement, „eigenes Lied“, „auto“ …) in der Form der Status-Badges. */
export function Tag({ icon, children, title }: { icon?: IconName; children: ReactNode; title?: string }) {
  return <span className="sb-badge is-neutral" title={title}>{icon && <Icon name={icon} size={14} />}{children}</span>;
}
