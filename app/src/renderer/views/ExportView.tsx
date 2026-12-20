// Formatierung & Export: Auswahl der Lieder, Folienvorschau (Textbox mit der Maus verschieben), Formatierung, ZIP-Export.
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as RPointerEvent } from "react";
import { useTranslation } from "react-i18next";
import { Button, Tabs } from "../../design-system/components";
import { Checkbox, Notice, Segmented, Select, Tag } from "../../ui";
import { saveResponse } from "../api/client";
import { KEYS, useApi, useExportSettings, useSongs } from "../api/hooks";
import type { ExportStyle, FontInfo, PreviewPara, PreviewResponse } from "../api/types";
import { collator } from "../../i18n";
import { Page } from "../Shell";
import { store, useApp } from "../store";
import { errText, SongBadge } from "./common";

type XFilter = "all" | "ct" | "manual" | "sel";
type Style = ExportStyle & Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export function ExportView() {
  const { t } = useTranslation();
  const api = useApi();
  const app = useApp();
  const qc = useQueryClient();
  const { songs, loaded } = useSongs();
  const settings = useExportSettings();
  const [style, setStyleState] = useState<Style | null>(null);
  const [saved, setSaved] = useState("");
  const [msg, setMsg] = useState<{ kind: "ok" | "warn" | "error" | "info"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [includeJson, setIncludeJson] = useState(false);
  const dragging = useRef(false);
  const saveTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => { if (settings.data && !style) setStyleState(settings.data.style as Style); }, [settings.data, style]);

  const save = useCallback(async (s: Style) => {
    clearTimeout(saveTimer.current);
    try {
      const res = await api.json<{ style: Style }>("/api/export/settings", { method: "PUT", body: s });
      if (!dragging.current) setStyleState((cur) => (JSON.stringify(cur) === JSON.stringify(s) ? res.style : cur)); // vom Server bereinigt
      qc.setQueryData(KEYS.exportSettings, (d: unknown) => (d ? { ...(d as object), style: res.style } : d));
      setSaved(t("export.saved"));
      app.bumpSync();
    } catch (err) {
      setSaved(t("export.saveFailed", { error: errText(err) }));
    }
  }, [api, qc, t, app]);

  /** Formatierung ändern: Vorschau sofort, speichern nach 500 ms (beim Ziehen erst am Ende). */
  const setStyle = useCallback((next: Style, persist = true) => {
    setStyleState(next);
    if (!persist) return;
    setSaved(t("export.changing"));
    clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => void save(next), 500);
  }, [save, t]);

  // Auswahl (gespeichert; beim ersten Mal alle)
  const [sel, setSel] = useState<Set<string> | null>(null);
  useEffect(() => {
    if (!loaded || sel) return;
    const savedSel = store.json<string[] | null>("export-sel", null);
    const ids = new Set(songs.map((s) => s.id));
    setSel(new Set(Array.isArray(savedSel) ? savedSel.filter((id) => ids.has(id)) : ids));
  }, [loaded, songs, sel]);
  const selection = useMemo(() => new Set([...(sel ?? [])].filter((id) => songs.some((s) => s.id === id))), [sel, songs]);
  const updateSel = (fn: (s: Set<string>) => void) => {
    const next = new Set(selection);
    fn(next);
    setSel(next);
    store.set("export-sel", JSON.stringify([...next]));
  };

  // Vorschau: zuerst das gewählte Lied aus der Bibliothek, sonst das erste ausgewählte
  const focus = app.exportFocus ?? (songs.find((s) => selection.has(s.id)) ?? songs[0])?.id ?? null;

  const download = async () => {
    const ids = songs.filter((s) => selection.has(s.id)).map((s) => s.id);
    if (!ids.length || !style) return;
    setBusy(true);
    setMsg({ kind: "info", text: t("export.converting") });
    try {
      await save(style);
      const res = await api.file("/api/export", { method: "POST", body: { ids: ids.length === songs.length ? null : ids, style, includeJson } });
      const failed = Number(res.headers.get("X-Export-Failed") || 0);
      const { name, size } = await saveResponse(res, "ProPresenter-Lieder.zip");
      const sz = size < 1048576 ? `${Math.ceil(size / 1024)} KB` : `${(size / 1048576).toFixed(1)} MB`;
      setMsg(failed ? { kind: "warn", text: t("export.failed", { count: failed }) } : { kind: "ok", text: t("export.done", { name, size: sz }) });
    } catch (err) {
      setMsg({ kind: "error", text: errText(err) });
    }
    setBusy(false);
  };

  return (
    <Page fill title={t("export.title")} lead={t("export.lead")} connection
      actions={<Button variant="primary" icon="download" disabled={!selection.size || busy} onClick={download}>
        {selection.size ? t("export.start", { count: selection.size }) : t("export.none")}</Button>}>
      <div className="export-grid">
        <SelectionPane selection={selection} updateSel={updateSel} focus={focus} includeJson={includeJson} setIncludeJson={setIncludeJson} msg={msg} />
        <PreviewPane id={focus} style={style} fonts={settings.data?.fonts ?? []} setStyle={setStyle} dragging={dragging} />
        <div className="panel">
          <div className="panel-head"><div className="row"><h2>{t("export.formatting")}</h2><span className="spacer" /><span className="caption">{saved}</span></div></div>
          <div className="panel-body">
            {style && settings.data ? (
              <StyleForm style={style} fonts={settings.data.fonts} setStyle={setStyle}
                reset={() => setStyle(structuredClone(settings.data!.defaults) as Style)} />
            ) : settings.error ? <div className="panel-pad"><Notice kind="error">{errText(settings.error)}</Notice></div> : null}
          </div>
        </div>
      </div>
    </Page>
  );
}

// ------------------------------------------------------------------ Auswahl

function SelectionPane({ selection, updateSel, focus, includeJson, setIncludeJson, msg }: {
  selection: Set<string>; updateSel: (fn: (s: Set<string>) => void) => void; focus: string | null;
  includeJson: boolean; setIncludeJson: (on: boolean) => void; msg: { kind: "ok" | "warn" | "error" | "info"; text: string } | null;
}) {
  const { t } = useTranslation();
  const app = useApp();
  const { songs } = useSongs();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<XFilter>("all");
  const query = q.trim().toLowerCase();
  const items = useMemo(() => {
    let list = songs;
    if (filter === "ct") list = list.filter((s) => !s.manual);
    else if (filter === "manual") list = list.filter((s) => s.manual);
    else if (filter === "sel") list = list.filter((s) => selection.has(s.id));
    if (query) list = list.filter((s) => query.split(/\s+/).every((w) => s.hay.includes(w)));
    const c = collator();
    return [...list].sort((a, b) => c.compare(a.exportName, b.exportName));
  }, [songs, filter, query, selection]);
  const filtered = Boolean(query) || filter !== "all";
  return (
    <div className="panel">
      <div className="panel-head">
        <input className="sb-input" type="search" value={q} placeholder={t("export.filter")} aria-label={t("export.filter")} onChange={(e) => setQ(e.target.value)} />
        <Tabs<XFilter> label={t("library.filter")} value={filter} onChange={setFilter}
          items={[{ id: "all", label: t("library.f.all") }, { id: "ct", label: "ChurchTools" }, { id: "manual", label: t("library.f.manual") }, { id: "sel", label: t("export.f.sel") }]} />
        <div className="row">
          <Button onClick={() => updateSel((s) => items.forEach((x) => s.add(x.id)))}>{filtered ? t("common.selectShown") : t("common.selectAll")}</Button>
          <Button variant="quiet" onClick={() => updateSel((s) => items.forEach((x) => s.delete(x.id)))}>{filtered ? t("common.unselectShown") : t("common.unselectAll")}</Button>
        </div>
      </div>
      <div className="panel-body">
        <ul className="list">
          {items.map((s) => (
            <li key={s.id} className="check-row" aria-current={s.id === focus}>
              <Checkbox checked={selection.has(s.id)} label={<span className="ui-visually-hidden">{t("export.choose", { title: s.title })}</span>}
                onChange={(on) => updateSel((x) => (on ? x.add(s.id) : x.delete(s.id)))} />
              <button type="button" className="list-item" style={{ padding: 0, minHeight: 0 }} aria-current={s.id === focus} onClick={() => app.previewSong(s.id, false)}
                title={t("export.exportName", { name: s.exportName })}>
                <span className="grow"><span className="item-title"><span>{s.exportName}</span><SongBadge song={s} /></span>
                  {s.author && <span className="item-meta">{s.author}</span>}</span>
              </button>
            </li>
          ))}
          {!items.length && <li className="list-empty">{t("common.noHits")}</li>}
        </ul>
      </div>
      <div className="panel-foot">
        <span className="caption">{t("export.selected", { count: selection.size, total: songs.length })}{filtered ? ` · ${t("common.shown", { count: items.length })}` : ""}</span>
        <Checkbox checked={includeJson} onChange={setIncludeJson} label={t("export.includeJson")} />
        {msg && <Notice kind={msg.kind}>{msg.text}</Notice>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Vorschau

const HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"] as const;
const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi);
const hexA = (hex: string, a: number) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
};
const titleStyle = (st: Style): Style => (st.title_center ? { ...st, margin_top: 0, margin_bottom: 0, valign: "middle" } : st);
const boxGeom = (st: Style): CSSProperties => ({
  left: st.margin_left, top: st.margin_top, width: 1920 - st.margin_left - st.margin_right, height: 1080 - st.margin_top - st.margin_bottom,
});

interface Drag { mode: string; x: number; y: number; scale: number; r: { l: number; t: number; r: number; b: number }; key: string }

function PreviewPane({ id, style, fonts, setStyle, dragging }: {
  id: string | null; style: Style | null; fonts: FontInfo[]; setStyle: (s: Style, persist?: boolean) => void; dragging: React.MutableRefObject<boolean>;
}) {
  const { t } = useTranslation();
  const api = useApi();
  const [data, setData] = useState<PreviewResponse | null>(null);
  const [error, setError] = useState("");
  const [showBox, setShowBox] = useState(() => Boolean(store.get("pv-box")));
  const [zoom, setZoom] = useState(() => Number(store.get("pv-zoom")) || 300);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [snap, setSnap] = useState({ x: false, y: false, info: "" });
  const lastId = useRef<string | null>(null);

  // Vorschau neu holen: sofort bei anderem Lied, sonst 120 ms nach der letzten Änderung, nie während des Ziehens.
  useEffect(() => {
    if (!id || !style || drag) return;
    const now = lastId.current !== id;
    lastId.current = id;
    const run = () => api.json<PreviewResponse>("/api/export/preview", { method: "POST", body: { id, style } })
      .then((d) => { setData(d); setError(""); }).catch((err) => setError(errText(err)));
    if (now) { void run(); return; }
    const timer = setTimeout(run, 120);
    return () => clearTimeout(timer);
  }, [id, style, drag, api]);

  const onPointerDown = (e: RPointerEvent<HTMLDivElement>, key: string) => {
    if (!style || e.button !== 0) return;
    const frame = e.currentTarget, thumb = frame.closest(".thumb") as HTMLElement;
    const handle = (e.target as HTMLElement).dataset.h;
    const r = frame.getBoundingClientRect(), z = 10;
    const v = e.clientY - r.top < z ? "n" : r.bottom - e.clientY < z ? "s" : "";
    const h = e.clientX - r.left < z ? "w" : r.right - e.clientX < z ? "e" : "";
    frame.setPointerCapture(e.pointerId);
    dragging.current = true;
    setDrag({
      mode: handle || v + h || "move", x: e.clientX, y: e.clientY, scale: thumb.clientWidth / 1920, key,
      r: { l: style.margin_left, t: style.margin_top, r: 1920 - style.margin_right, b: 1080 - style.margin_bottom },
    });
    e.preventDefault();
  };
  const onPointerMove = (e: RPointerEvent<HTMLDivElement>) => {
    if (!drag || !style) return;
    const dx = (e.clientX - drag.x) / drag.scale, dy = (e.clientY - drag.y) / drag.scale;
    const sn = e.shiftKey ? 0 : 10 / drag.scale; // 10 Bildschirmpixel, Umschalt: ohne Einrasten
    const near = (v: number, target: number) => sn > 0 && Math.abs(v - target) < sn;
    const MIN = 100, m = drag.mode;
    let { l, t: tp, r, b } = drag.r, sx = false, sy = false;
    if (m === "move") {
      const w = r - l, hh = b - tp;
      l = clamp(l + dx, 0, 1920 - w); tp = clamp(tp + dy, 0, 1080 - hh);
      if (near(l + w / 2, 960)) { l = 960 - w / 2; sx = true; } else if (near(l, 0)) l = 0; else if (near(l + w, 1920)) l = 1920 - w;
      if (near(tp + hh / 2, 540)) { tp = 540 - hh / 2; sy = true; } else if (near(tp, 0)) tp = 0; else if (near(tp + hh, 1080)) tp = 1080 - hh;
      r = l + w; b = tp + hh;
    } else {
      if (m.includes("w")) { l = clamp(l + dx, 0, r - MIN); if (near(l, 0)) l = 0; else if (near(l, 1920 - r)) { l = 1920 - r; sx = true; } }
      if (m.includes("e")) { r = clamp(r + dx, l + MIN, 1920); if (near(r, 1920)) r = 1920; else if (near(1920 - r, l)) { r = 1920 - l; sx = true; } }
      if (m.includes("n")) { tp = clamp(tp + dy, 0, b - MIN); if (near(tp, 0)) tp = 0; else if (near(tp, 1080 - b)) { tp = 1080 - b; sy = true; } }
      if (m.includes("s")) { b = clamp(b + dy, tp + MIN, 1080); if (near(b, 1080)) b = 1080; else if (near(1080 - b, tp)) { b = 1080 - tp; sy = true; } }
    }
    [l, tp, r, b] = [l, tp, r, b].map(Math.round);
    setSnap({ x: sx, y: sy, info: `x ${l}  y ${tp}  ·  ${r - l} × ${b - tp}` });
    setStyle({ ...style, margin_left: l, margin_top: tp, margin_right: 1920 - r, margin_bottom: 1080 - b }, false);
  };
  const endDrag = () => {
    if (!drag || !style) return;
    dragging.current = false;
    setDrag(null);
    setStyle({ ...style }); // speichern, Vorschau neu
  };

  const cards: { key: string; paras: PreviewPara[]; title: boolean; hotkey: string; color: string; name: string; label: string }[] = [];
  for (const [gi, g] of (data?.groups ?? []).entries()) {
    g.slides.forEach((paras, i) => cards.push({
      key: `${gi}-${i}`, paras, title: Boolean(g.title), hotkey: i === 0 ? g.hotkey : "", color: g.color, name: g.name,
      label: g.slides.length > 1 ? `${g.name} · ${i + 1}/${g.slides.length}` : g.name,
    }));
  }

  return (
    <div className="panel">
      <div className="panel-head">
        <div className="row">
          <div className="grow" style={{ flex: 1, minWidth: 0 }}>
            <h2>{data?.exportName || data?.title || t("export.preview")}</h2>
            {data && <div className="caption">{data.notes} · {t("export.file", { name: data.exportName })}</div>}
          </div>
          <Checkbox checked={showBox} label={t("export.showBox")} onChange={(on) => { setShowBox(on); store.set("pv-box", on ? "1" : ""); }} />
          <label className="row caption">{t("export.size")}
            <input type="range" min={180} max={640} step={20} value={zoom} aria-label={t("export.size")}
              onChange={(e) => { setZoom(Number(e.target.value)); store.set("pv-zoom", e.target.value); }} /></label>
        </div>
      </div>
      <div className="panel-body">
        {error && <div className="panel-pad"><Notice kind="error">{error}</Notice></div>}
        {!id && <p className="list-empty">{t("export.pickSong")}</p>}
        {style && (
          <div className={showBox ? "slides show-box" : "slides"} style={{ "--thumb": `${zoom}px` } as CSSProperties}
            onPointerMove={onPointerMove} onPointerUp={endDrag} onPointerCancel={endDrag}>
            {cards.map((c) => (
              <div key={c.key} className="slide-card">
                <SlideThumb paras={c.paras} style={c.title ? titleStyle(style) : style} raw={style} fonts={fonts} isTitle={c.title}
                  dragging={drag?.key === c.key} snap={drag?.key === c.key ? snap : null} onFrameDown={(e) => onPointerDown(e, c.key)}
                  hotkey={c.hotkey} hotkeyLabel={t("export.hotkey")} frameTitle={t("export.dragHint")}>
                  {(state) => (
                    <div className="cap"><span className="swatch" style={{ background: c.color }} />{c.label}
                      <span className="warn-tag">{state.over ? <Tag icon="alert">{t("export.overflow")}</Tag> : state.k < 0.999 ? <Tag>{t("export.shrunk", { pct: Math.round(state.k * 100) })}</Tag> : null}</span>
                    </div>
                  )}
                </SlideThumb>
              </div>
            ))}
            {data && !cards.length && <p className="subtle">{t("export.noSlides")}</p>}
          </div>
        )}
      </div>
    </div>
  );
}

function SlideThumb({ paras, style: st, raw, fonts, isTitle, dragging, snap, onFrameDown, hotkey, hotkeyLabel, frameTitle, children }: {
  paras: PreviewPara[]; style: Style; raw: Style; fonts: FontInfo[]; isTitle: boolean; dragging: boolean; snap: { x: boolean; y: boolean; info: string } | null;
  onFrameDown: (e: RPointerEvent<HTMLDivElement>) => void; hotkey: string; hotkeyLabel: string; frameTitle: string;
  children: (s: { over: boolean; k: number }) => React.ReactNode;
}) {
  const thumb = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState({ over: false, k: 1 });

  // Auf Vorschaugröße skalieren; Überlauf markieren bzw. (wie ProPresenter) Schrift verkleinern.
  const measure = useCallback(() => {
    const el = thumb.current;
    if (!el) return;
    const stage = el.querySelector<HTMLElement>(".stage")!, box = stage.querySelector<HTMLElement>(".box")!, content = box.querySelector<HTMLElement>(".content")!;
    const scale = el.clientWidth / 1920 || 0.15;
    stage.style.transform = `scale(${scale})`;
    stage.style.setProperty("--inv", (1 / scale).toFixed(3));
    content.style.setProperty("--k", "1");
    let k = 1;
    for (let i = 0; i < 4 && content.scrollHeight > box.clientHeight + 1; i++) {
      if (!raw.shrink_to_fit && raw.slide_break !== "paragraph") break;
      k *= box.clientHeight / content.scrollHeight;
      content.style.setProperty("--k", k.toFixed(3));
    }
    const over = content.scrollHeight > box.clientHeight + 1;
    setFit((f) => (f.over === over && Math.abs(f.k - k) < 0.001 ? f : { over, k }));
  }, [raw.shrink_to_fit, raw.slide_break]);
  useLayoutEffect(measure);
  useEffect(() => {
    const ro = new ResizeObserver(() => measure());
    if (thumb.current) ro.observe(thumb.current);
    return () => ro.disconnect();
  }, [measure]);

  const fontCss = (name: string) => `${(fonts.find((f) => f.name === name) ?? { css: "Helvetica" }).css}, Helvetica, Arial, sans-serif`;
  const paraStyle = (ts: Record<string, any>): CSSProperties => ({ // eslint-disable-line @typescript-eslint/no-explicit-any
    fontFamily: fontCss(ts.font), fontSize: `calc(${ts.size}px * var(--k, 1))`, color: ts.color, fontWeight: ts.bold ? 700 : 400,
    fontStyle: ts.italic ? "italic" : "normal", letterSpacing: `calc(${st.letter_spacing || 0}px * var(--k, 1))`,
    lineHeight: 1.2 * (st.line_spacing || 1), textTransform: ts.uppercase ? "uppercase" : undefined,
    ...(st.outline ? { WebkitTextStroke: `calc(${st.outline_width * 2}px * var(--k, 1)) ${st.outline_color}`, paintOrder: "stroke fill" } : {}),
  });
  const shadow = st.shadow ? (() => {
    const d = st.shadow_distance / Math.SQRT2; // 315° = nach rechts unten
    return `${d.toFixed(1)}px ${d.toFixed(1)}px ${st.shadow_blur}px ${hexA(st.shadow_color, st.shadow_opacity)}`;
  })() : undefined;
  const justify = { top: "flex-start", middle: "center", bottom: "flex-end" }[st.valign as string];
  const geom = boxGeom(st);

  return (
    <>
      <div ref={thumb} className={["thumb", fit.over && "overflow", dragging && "dragging", snap?.x && "snap-x", snap?.y && "snap-y"].filter(Boolean).join(" ")}>
        <div className="stage" style={{ background: st.background }}>
          <div className="box" style={{ ...geom, justifyContent: justify, textAlign: st.align as CSSProperties["textAlign"], background: st.box_fill ? hexA(st.box_color, st.box_opacity) : undefined, textShadow: shadow }}>
            <div className="content">
              {paras.map((p, i) => {
                if (p.kind === "spacer" || p.kind === "gap") return <div key={i} className="p" style={{ fontSize: `calc(${p.kind === "gap" ? st.meta_size * 0.6 : st.pair_spacing}px * var(--k, 1))` }}>{"\u00a0"}</div>;
                const ts = p.kind === "title" ? { ...st.main, size: st.title_size } : p.kind === "meta" ? { ...st.main, size: st.meta_size, bold: false, italic: false, uppercase: false }
                  : p.kind === "main" ? st.main : st.translation;
                return <div key={i} className="p" style={paraStyle(ts as Record<string, unknown>)}>{p.text}</div>;
              })}
            </div>
          </div>
          {!(isTitle && raw.title_center) && (
            <div className="frame" style={geom} title={frameTitle} onPointerDown={onFrameDown}>
              {HANDLES.map((h) => <div key={h} className="h" data-h={h} />)}
            </div>
          )}
          <div className="guide gx" /><div className="guide gy" />
        </div>
        {hotkey && <span className="hk"><Tag title={hotkeyLabel}>{hotkey}</Tag></span>}
        <span className="drag-info">{snap?.info}</span>
      </div>
      {children(fit)}
    </>
  );
}

// ------------------------------------------------------------------ Formatierung

type FieldDef = [key: string, type: "number" | "color" | "check" | "font" | "seg" | "toggles", opt?: { min: number; max: number; step?: number } | string[]];
const STYLE_FORM: [group: string, rows: FieldDef[]][] = [
  ["slide", [["slide_break", "seg", ["lines", "paragraph"]], ["lines_per_slide", "number", { min: 1, max: 12 }], ["smart_breaks", "check"],
    ["pairs_per_slide", "number", { min: 1, max: 6 }], ["background", "color"], ["blank_first", "check"]]],
  ["titleSlide", [["title_slide", "check"], ["title_size", "number", { min: 8, max: 300 }], ["title_meta", "check"], ["meta_size", "number", { min: 8, max: 300 }], ["title_center", "check"]]],
  ["lyrics", [["main.font", "font"], ["main.size", "number", { min: 8, max: 300 }], ["main.color", "color"], ["main", "toggles"]]],
  ["translation", [["translation.font", "font"], ["translation.size", "number", { min: 8, max: 300 }], ["translation.color", "color"], ["translation", "toggles"],
    ["pair_spacing", "number", { min: 0, max: 200 }]]],
  ["alignment", [["align", "seg", ["left", "center", "right"]], ["valign", "seg", ["top", "middle", "bottom"]]]],
  ["box", [["margin_top", "number", { min: 0, max: 1030 }], ["margin_bottom", "number", { min: 0, max: 1030 }], ["margin_left", "number", { min: 0, max: 1870 }],
    ["margin_right", "number", { min: 0, max: 1870 }], ["box_fill", "check"], ["box_color", "color"], ["box_opacity", "number", { min: 0, max: 1, step: 0.05 }]]],
  ["outline", [["outline", "check"], ["outline_width", "number", { min: 0.5, max: 20, step: 0.5 }], ["outline_color", "color"]]],
  ["shadow", [["shadow", "check"], ["shadow_color", "color"], ["shadow_blur", "number", { min: 0, max: 50 }], ["shadow_distance", "number", { min: 0, max: 100 }],
    ["shadow_opacity", "number", { min: 0, max: 1, step: 0.05 }]]],
  ["spacing", [["letter_spacing", "number", { min: -10, max: 50, step: 0.5 }], ["line_spacing", "number", { min: 0.5, max: 3, step: 0.05 }]]],
  ["effects", [["shrink_to_fit", "check"]]],
];
const getPath = (o: Record<string, any>, p: string): unknown => p.split(".").reduce((x, k) => x?.[k], o); // eslint-disable-line @typescript-eslint/no-explicit-any
function setPath<T extends Record<string, unknown>>(o: T, p: string, v: unknown): T {
  const [a, b] = p.split(".");
  return (b ? { ...o, [a]: { ...(o[a] as object), [b]: v } } : { ...o, [a]: v }) as T;
}
const PARA_OFF = ["lines_per_slide", "smart_breaks", "pairs_per_slide", "shrink_to_fit"];
const SUB: Record<string, string> = { outline_width: "outline", outline_color: "outline", shadow_color: "shadow", shadow_blur: "shadow", shadow_distance: "shadow", shadow_opacity: "shadow" };
const HK_KEYS = ["", ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"];

function NumberInput({ value, onChange, min, max, step = 1, disabled, label }: { value: number; onChange: (v: number) => void; min: number; max: number; step?: number; disabled?: boolean; label: string }) {
  const [text, setText] = useState(String(value));
  const focused = useRef(false);
  useEffect(() => { if (!focused.current) setText(String(value)); }, [value]);
  return (
    <input className="sb-input" type="number" aria-label={label} value={text} min={min} max={max} step={step} disabled={disabled}
      onFocus={() => (focused.current = true)} onBlur={() => { focused.current = false; setText(String(value)); }}
      onChange={(e) => { setText(e.target.value); if (e.target.value !== "" && !Number.isNaN(Number(e.target.value))) onChange(Number(e.target.value)); }} />
  );
}

function StyleForm({ style, fonts, setStyle, reset }: { style: Style; fonts: FontInfo[]; setStyle: (s: Style) => void; reset: () => void }) {
  const { t } = useTranslation();
  const para = style.slide_break === "paragraph";
  const [hk, setHk] = useState<{ name: string; key: string }[]>(() => Object.entries(style.hotkeys || {}).map(([name, key]) => ({ name, key })));
  const hkFrom = useRef(style.hotkeys);
  useEffect(() => { // Zurücksetzen: Tabelle neu aus der Formatierung
    if (style.hotkeys !== hkFrom.current && JSON.stringify(style.hotkeys) !== JSON.stringify(Object.fromEntries(hk.filter((r) => r.name.trim()).map((r) => [r.name.trim().replace(/\s+/g, " "), r.key])))) {
      setHk(Object.entries(style.hotkeys || {}).map(([name, key]) => ({ name, key })));
    }
    hkFrom.current = style.hotkeys;
  }, [style.hotkeys, hk]);
  const setRows = (rows: { name: string; key: string }[]) => {
    setHk(rows);
    const hotkeys: Record<string, string> = {};
    rows.forEach((r) => { const n = r.name.trim().replace(/\s+/g, " "); if (n) hotkeys[n] = r.key; });
    hkFrom.current = hotkeys;
    setStyle({ ...style, hotkeys });
  };
  const keyCount: Record<string, number> = {};
  hk.forEach((r) => { if (r.key) keyCount[r.key] = (keyCount[r.key] || 0) + 1; });

  const field = ([key, type, opt]: FieldDef) => {
    const label = t(`export.f.${key.replace(".", "_")}`);
    const off = (para && PARA_OFF.includes(key)) || (SUB[key] && !style[SUB[key]]);
    const value = key === "shrink_to_fit" && para ? true : getPath(style, key);
    const set = (v: unknown) => setStyle(setPath(style, key, v));
    let input: React.ReactNode;
    if (type === "number") {
      const o = opt as { min: number; max: number; step?: number };
      input = <NumberInput label={label} value={value as number} min={o.min} max={o.max} step={o.step} disabled={Boolean(off)} onChange={set} />;
    } else if (type === "color") input = <input type="color" aria-label={label} value={value as string} disabled={Boolean(off)} onChange={(e) => set(e.target.value)} />;
    else if (type === "check") input = <Checkbox checked={Boolean(value)} disabled={Boolean(off)} onChange={set} label={<span className="ui-visually-hidden">{label}</span>} />;
    else if (type === "font") {
      input = <Select aria-label={label} value={value as string} onChange={(e) => set(e.target.value)}>
        {fonts.map((f) => <option key={f.name} value={f.name} style={{ fontFamily: f.css }}>{f.name}{f.windows ? ` ${t("export.alsoWindows")}` : ""}</option>)}
      </Select>;
    } else if (type === "seg") {
      input = <Segmented label={label} value={value as string} onChange={set} items={(opt as string[]).map((v) => ({ id: v, label: t(`export.v.${v}`) }))} />;
    } else {
      input = (
        <div className="toggles">
          {(["bold", "italic", "uppercase"] as const).map((x) => (
            <button key={x} type="button" aria-pressed={Boolean(getPath(style, `${key}.${x}`))} title={t(`export.v.${x}`)}
              onClick={() => setStyle(setPath(style, `${key}.${x}`, !getPath(style, `${key}.${x}`)))}>{t(`export.v.${x}Short`)}</button>
          ))}
        </div>
      );
    }
    return (
      <div key={key} className={off ? "st-row is-off" : "st-row"} title={para && PARA_OFF.includes(key) ? t("export.paraHint") : undefined}>
        <span>{label}</span>{input}
      </div>
    );
  };

  return (
    <div className="style-form">
      {STYLE_FORM.map(([group, rows]) => (
        <fieldset key={group}><legend>{t(`export.g.${group}`)}</legend>{rows.map(field)}</fieldset>
      ))}
      <fieldset>
        <legend>{t("export.g.hotkeys")}</legend>
        <div className="st-row"><span>{t("export.f.hotkeys_enabled")}</span>
          <Checkbox checked={Boolean(style.hotkeys_enabled)} onChange={(on) => setStyle({ ...style, hotkeys_enabled: on })} label={<span className="ui-visually-hidden">{t("export.f.hotkeys_enabled")}</span>} /></div>
        {hk.map((r, i) => (
          <div key={i} className="hk-row">
            <input className="sb-input" value={r.name} placeholder={t("export.hkName")} aria-label={t("export.hkGroup")}
              onChange={(e) => setRows(hk.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
            <Select aria-label={t("export.hkKey")} value={r.key} className={r.key && keyCount[r.key] > 1 ? "is-dup" : undefined}
              title={r.key && keyCount[r.key] > 1 ? t("export.hkDup") : undefined}
              onChange={(e) => setRows(hk.map((x, j) => (j === i ? { ...x, key: e.target.value } : x)))}>
              {HK_KEYS.map((k) => <option key={k} value={k}>{k || "–"}</option>)}
            </Select>
            <Button variant="quiet" icon="close" aria-label={t("export.hkRemove")} title={t("export.hkRemove")} onClick={() => setRows(hk.filter((_, j) => j !== i))} />
          </div>
        ))}
        <div><Button icon="plus" onClick={() => setHk([...hk, { name: "", key: "" }])}>{t("export.hkAdd")}</Button></div>
        <p className="caption">{t("export.hkHelp")}</p>
      </fieldset>
      <div><Button onClick={reset}>{t("export.reset")}</Button></div>
      <p className="caption">{t("export.formHelp")}</p>
    </div>
  );
}
