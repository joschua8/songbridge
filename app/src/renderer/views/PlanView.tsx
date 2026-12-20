// Ablaufplan: Termin wählen, Ablauf prüfen (Lieder, Medien, Makros), als ProPresenter-Playlist herunterladen.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, StatusBadge } from "../../design-system/components";
import { Checkbox, EmptyState, Notice, Segmented, Tag } from "../../ui";
import { headerJson, saveResponse } from "../api/client";
import { useApi, useCt, useHandleLoginError, useLibrary, useSaveLibrary } from "../api/hooks";
import type { CtEvent, LibraryResponse, PlanItem, PlanResponse, PlaylistSettings } from "../api/types";
import { fmtDateTime } from "../../i18n";
import { Page } from "../Shell";
import { store, useApp } from "../store";
import { errText } from "./common";

type Row = PlanItem & { include: boolean; touched: boolean; rel: string; manual: boolean; pptMode?: "images" | "pptx" };
interface Plan { event: CtEvent; agenda: { isFinal: boolean }; rows: Row[] }

const isoDay = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const isPptx = (r: PlanItem) => r.type === "media" && r.media?.kind === "slides" && /\.pptx$/i.test(r.media.name || r.title || "");
const pptMode = (r: Row) => r.pptMode || (store.get("pptPrep") as "images" | "pptx" | null) || "pptx";
const fmtEvent = (iso: string) => fmtDateTime(iso, { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

export function defaultInclude(row: PlanItem, s: PlaylistSettings): boolean {
  if (row.auto === "vaterunser") return Boolean(s.add_lords_prayer);
  if (row.auto === "stille") return Boolean(s.add_silence) && !row.error;
  if (row.auto === "pdf") return Boolean(s.convert_pdfs);
  if (row.type === "macro") return true;
  // Ablaufpunkt mit Makro an der Kopfzeile: Kopfzeile übernehmen, sonst ginge das Makro verloren
  if (s.macros_enabled !== false && (row.macros || []).some((m) => m.on)) return true;
  if (row.type === "media") return !row.error;
  if (row.before && !s.include_before) return false;
  if (row.type === "normal") return Boolean(s.include_items);
  return true;
}

export function PlanView() {
  const { t } = useTranslation();
  const api = useApi();
  const app = useApp();
  const ct = useCt();
  const lib = useLibrary();
  const loginError = useHandleLoginError();
  const settings = lib.data?.settings;

  const [from, setFrom] = useState(() => isoDay(new Date(Date.now() - 7 * 864e5)));
  const [to, setTo] = useState(() => isoDay(new Date(Date.now() + 56 * 864e5)));
  const [events, setEvents] = useState<CtEvent[]>([]);
  const [evInfo, setEvInfo] = useState("");
  const [evQ, setEvQ] = useState("");
  const [sel, setSel] = useState<CtEvent | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planState, setPlanState] = useState<{ loading?: boolean; error?: string; warn?: boolean; notes: string[]; libraryFound: boolean }>({ notes: [], libraryFound: true });
  const [name, setName] = useState("");
  const [result, setResult] = useState<{ kind: "ok" | "error" | "info"; text: string; notes?: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState("");
  const selRef = useRef<CtEvent | null>(null);
  const planRef = useRef<Plan | null>(null);
  planRef.current = plan;

  const saveLib = useSaveLibrary();

  const loadPlan = useCallback(async (ev: CtEvent) => {
    selRef.current = ev;
    setSel(ev);
    setResult(null);
    setPlanState({ loading: true, notes: [], libraryFound: true });
    try {
      const data = await api.json<PlanResponse>(`/api/ct/events/${ev.id}/plan?name=${encodeURIComponent(ev.name)}&start=${encodeURIComponent(ev.start || "")}`);
      if (selRef.current !== ev) return; // inzwischen anderer Termin gewählt
      const s = (await lib.refetch()).data?.settings ?? settings;
      const prev = planRef.current && planRef.current.event.id === ev.id ? new Map(planRef.current.rows.map((r) => [r.id, r])) : null;
      setPlan({
        event: ev, agenda: data.agenda, rows: data.items.map((r) => {
          const old = prev?.get(r.id);
          return { ...r, include: old?.touched ? old.include : s ? defaultInclude(r, s) : true, touched: old?.touched ?? false,
            rel: old?.manual ? old.rel : r.match?.doc?.rel ?? "", manual: old?.manual ?? false, pptMode: old?.pptMode };
        }),
      });
      setName(data.playlistName);
      setPlanState({ notes: data.notes || [], libraryFound: data.libraryFound });
    } catch (err) {
      if (loginError(err)) { setPlan(null); setPlanState({ notes: [], libraryFound: true }); return; }
      setPlan(null);
      setPlanState({ error: errText(err), warn: (err as { status?: number }).status === 404, notes: [], libraryFound: true });
    }
  }, [api, lib, settings, loginError]);

  const loadEvents = useCallback(async () => {
    if (!ct.loggedIn) { setEvents([]); return; }
    setEvInfo(t("plan.loadingEvents"));
    try {
      const data = await api.json<{ events: CtEvent[] }>(`/api/ct/events?from=${from}&to=${to}`);
      setEvents(data.events);
      setEvInfo("");
      if (!selRef.current) { // nächsten Termin vorwählen
        const next = data.events.find((e) => new Date(e.start).getTime() > Date.now() - 6 * 3600e3);
        if (next) void loadPlan(next);
      }
    } catch (err) {
      loginError(err);
      setEvents([]);
      setEvInfo(errText(err));
    }
  }, [api, ct.loggedIn, from, to, loadPlan, loginError, t]);

  // Anmeldung kann inzwischen in den Einstellungen passiert sein: Termine neu laden, wenn sich das Konto ändert.
  const account = ct.loggedIn ? `${ct.url}|${ct.user}` : "";
  useEffect(() => {
    selRef.current = null;
    setSel(null);
    setPlan(null);
    void loadEvents();
  }, [account]);
  useEffect(() => { void loadEvents(); }, [from, to]);

  // Bibliothek oder Regeln geändert: neu zuordnen
  const firstEpoch = useRef(app.planEpoch);
  useEffect(() => {
    if (app.planEpoch !== firstEpoch.current && selRef.current && ct.loggedIn) void loadPlan(selRef.current);
  }, [app.planEpoch]);

  const setSetting = async (key: keyof PlaylistSettings, value: boolean) => {
    if (!settings) return;
    const next = { ...settings, [key]: value } as PlaylistSettings;
    if (plan) {
      const auto = ({ add_lords_prayer: "vaterunser", add_silence: "stille", convert_pdfs: "pdf" } as Record<string, string>)[key as string];
      setPlan({ ...plan, rows: plan.rows.map((r) => {
        if (auto && r.auto === auto) return { ...r, include: defaultInclude(r, next), touched: false };
        if (["include_items", "include_before", "macros_enabled"].includes(key as string) && !r.touched) return { ...r, include: defaultInclude(r, next) };
        return r;
      }) });
    }
    setSaved(t("common.saving"));
    try { await saveLib({ [key]: value }); setSaved(t("common.saved")); app.bumpSync(); }
    catch (err) { setSaved(""); setResult({ kind: "error", text: errText(err) }); }
  };

  const updateRow = (i: number, patch: Partial<Row>) => plan && setPlan({ ...plan, rows: plan.rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) });

  const macrosOn = settings?.macros_enabled !== false;
  const canStart = Boolean(plan?.rows.some((r) => r.include && (macrosOn || r.type !== "macro")));

  const start = async () => {
    if (!plan || !settings) return;
    setBusy(true);
    const slow = plan.rows.some((r) => r.include && r.type === "media" && r.media?.source === "ct");
    setResult(slow ? { kind: "info", text: t("plan.loadingFiles") } : null);
    try {
      const res = await api.file("/api/playlist", { method: "POST", body: {
        name, settings,
        items: plan.rows.map((r) => ({ type: r.type, title: r.title, include: r.include, rel: r.type === "song" ? r.rel : "", media: r.media || null,
          auto: r.auto || "", macros: r.macros || [], macro: r.macro || null, tech_note: r.tech_note || "", pptMode: isPptx(r) ? pptMode(r) : "" })),
      } });
      const notes = headerJson<string[]>(res, "X-Playlist-Notes", []);
      const items = res.headers.get("X-Playlist-Items");
      const { name: file } = await saveResponse(res, "Ablaufplan.proPlaylist");
      setResult({ kind: "ok", text: t("plan.done", { file, count: Number(items) }), notes });
    } catch (err) {
      setResult({ kind: "error", text: errText(err) });
    }
    setBusy(false);
  };

  const shown = events.filter((e) => !evQ.trim() || `${e.name} ${e.calendar} ${fmtEvent(e.start)}`.toLowerCase().includes(evQ.trim().toLowerCase()));

  return (
    <Page fill title={t("plan.title")} lead={t("plan.lead")} connection
      actions={<Button variant="primary" icon="download" disabled={!canStart || busy} onClick={start}>{t("plan.start")}</Button>}>
      <div className="plan-grid">
        <div className="panel">
          <div className="panel-head">
            <input className="sb-input" type="search" value={evQ} placeholder={t("plan.filterEvents")} aria-label={t("plan.filterEvents")} onChange={(e) => setEvQ(e.target.value)} />
            <div className="range">
              <input className="sb-input" type="date" value={from} aria-label={t("plan.from")} onChange={(e) => setFrom(e.target.value)} />
              <input className="sb-input" type="date" value={to} aria-label={t("plan.to")} onChange={(e) => setTo(e.target.value)} />
              <Button icon="refresh" aria-label={t("plan.reload")} title={t("plan.reload")} onClick={() => void loadEvents()} />
            </div>
          </div>
          <div className="panel-body">
            <ul className="list">
              {shown.map((e) => (
                <li key={e.id}>
                  <button type="button" className="list-item" aria-current={sel?.id === e.id} onClick={() => void loadPlan(e)}>
                    <span className="grow">
                      <span className="item-title"><span>{e.name}</span>{e.canceled && <StatusBadge status="missing">{t("plan.canceled")}</StatusBadge>}</span>
                      <span className="item-meta">{fmtEvent(e.start)}{e.calendar ? ` · ${e.calendar}` : ""}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <div className="list-foot">{!ct.loggedIn ? t("plan.notLoggedInShort") : evInfo || t("plan.events", { count: shown.length })}</div>
        </div>

        <div className="panel">
          <div className="panel-head">
            <div className="row">
              <div style={{ flex: 1, minWidth: 0 }}>
                <h2>{sel?.name ?? t("plan.title")}</h2>
                {sel && <div className="caption">{fmtEvent(sel.start)}{plan && !plan.agenda.isFinal ? ` · ${t("plan.draft")}` : ""}</div>}
              </div>
              {plan && settings && <PlanStats rows={plan.rows} />}
            </div>
            {!planState.libraryFound && <Notice kind="warn" action={<Button onClick={() => app.go("settings")}>{t("common.toSettings")}</Button>}>{t("plan.noLibrary")}</Notice>}
            {planState.notes.map((n, i) => <Notice key={i} kind="warn">{n}</Notice>)}
          </div>
          <div className="panel-body">
            {!ct.loggedIn ? (
              <EmptyState icon="calendar" title={t("plan.notLoggedIn")} action={<Button onClick={() => app.go("settings")}>{t("common.toSettings")}</Button>}>{t("plan.notLoggedInText")}</EmptyState>
            ) : planState.loading ? <p className="list-empty">{t("plan.loadingPlan")}</p>
              : planState.error ? <div className="panel-pad"><Notice kind={planState.warn ? "warn" : "error"}>{planState.error}</Notice></div>
              : !plan ? <EmptyState icon="calendar" title={t("plan.pickEvent")}>{t("plan.pickEventText")}</EmptyState>
              : !plan.rows.length ? <p className="list-empty">{t("plan.empty")}</p>
              : settings && lib.data && (
                <ul className="list">
                  {plan.rows.map((r, i) => (r.type === "macro" && !macrosOn ? null : (
                    <li key={`${r.id}-${i}`}><PlanRow row={r} index={i} settings={settings} library={lib.data!} update={updateRow} /></li>
                  )))}
                </ul>
              )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-head"><div className="row"><h2>{t("plan.playlist")}</h2><span className="spacer" /><span className="caption">{saved}</span></div></div>
          <div className="panel-body panel-pad">
            <div className="sb-field">
              <label className="sb-label" htmlFor="pl-name">{t("plan.playlistName")}</label>
              <input id="pl-name" className="sb-input" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            {result && (
              <Notice kind={result.kind}>
                {result.text}
                {result.notes && result.notes.length > 0 && (<><div><b>{t("plan.notes", { count: result.notes.length })}</b></div><ul>{result.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></>)}
              </Notice>
            )}
            {settings && (
              <>
                <Checkbox checked={Boolean(settings.include_items)} onChange={(on) => setSetting("include_items", on)} label={t("plan.s.include_items")} title={t("plan.s.include_itemsHint")} />
                <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, gap: 0 }}>
                  <legend className="sb-label" style={{ marginBottom: 4 }}>{t("plan.autoInsert")}</legend>
                  <Checkbox checked={Boolean(settings.add_lords_prayer)} onChange={(on) => setSetting("add_lords_prayer", on)} label={t("plan.s.add_lords_prayer")} />
                  <Checkbox checked={Boolean(settings.add_silence)} onChange={(on) => setSetting("add_silence", on)} label={t("plan.s.add_silence")} />
                  <Checkbox checked={Boolean(settings.convert_pdfs)} onChange={(on) => setSetting("convert_pdfs", on)} label={t("plan.s.convert_pdfs")} title={t("plan.s.convert_pdfsHint")} />
                  <Checkbox checked={settings.macros_enabled !== false} onChange={(on) => setSetting("macros_enabled", on)} label={t("plan.s.macros_enabled")} title={t("plan.s.macros_enabledHint")} />
                </fieldset>
                <Checkbox checked={Boolean(settings.embed_songs)} onChange={(on) => setSetting("embed_songs", on)} label={t("plan.s.embed_songs")} title={t("plan.s.embed_songsHint")} />
              </>
            )}
          </div>
        </div>
      </div>
    </Page>
  );
}

function rowStatus(r: Row): "exact" | "normalized" | "similar" | "missing" | "manual" | null {
  if (r.type !== "song") return null;
  if (r.manual) return r.rel ? "manual" : "missing";
  return r.rel ? r.match?.status ?? "missing" : "missing";
}

function PlanStats({ rows }: { rows: Row[] }) {
  const { t } = useTranslation();
  const songs = rows.filter((r) => r.type === "song" && r.include);
  const count = (...st: string[]) => songs.filter((r) => st.includes(rowStatus(r) ?? "")).length;
  const ok = count("exact", "normalized", "manual"), sim = count("similar"), miss = count("missing");
  return (
    <div className="row tight">
      <StatusBadge status="synced">{t("plan.stat.ok", { count: ok })}</StatusBadge>
      {sim > 0 && <StatusBadge status="changed" icon="alert">{t("plan.stat.similar", { count: sim })}</StatusBadge>}
      {miss > 0 && <StatusBadge status="missing">{t("plan.stat.missing", { count: miss })}</StatusBadge>}
    </div>
  );
}

function PlanRow({ row: r, index: i, settings, library, update }: { row: Row; index: number; settings: PlaylistSettings; library: LibraryResponse; update: (i: number, p: Partial<Row>) => void }) {
  const { t } = useTranslation();
  const [picking, setPicking] = useState(false);
  const [pickText, setPickText] = useState("");
  const [pickError, setPickError] = useState(false);
  const docByRel = useMemo(() => new Map(library.docs.map((d) => [d.rel, d])), [library.docs]);
  const docByLabel = useMemo(() => new Map(library.docs.map((d) => [`${d.library}/${d.name}`, d])), [library.docs]);
  const macrosOn = settings.macros_enabled !== false;
  const fmtDur = (s?: number) => (s ? t("plan.minutes", { count: Math.round(s / 60) }) : "");
  const sub = [r.before ? t("plan.beforeStart") : "", fmtDur(r.duration), r.responsible].filter(Boolean).join(" · ");
  const auto = r.auto ? <Tag icon="info" title={t("plan.autoHint")}>{t("plan.auto")}</Tag> : null;
  const kind = r.type === "header" ? "header" : r.type;

  let body: React.ReactNode;
  if (r.type === "macro") {
    const m = r.macro;
    body = <>
      <div className="item-title"><span>{t("plan.macro", { name: m?.name || r.title })}</span>{auto}</div>
      <div className="item-meta">{r.position === "after" ? t("plan.macroAfter", { target: r.target || "" }) : t("plan.macroBefore", { target: r.target || "" })}</div>
    </>;
  } else if (r.type === "media") {
    const md = r.media;
    const what = md?.source === "silence" ? t("plan.media.silence", { count: md.count || 0 })
      : md?.kind === "slides" ? (isPptx(r) && pptMode(r) === "pptx" ? t("plan.media.pptx") : t("plan.media.slides"))
      : md?.kind === "pro" ? t("plan.media.pro")
      : md?.kind === "pdf" ? (r.include ? t("plan.media.pdf") : t("plan.media.pdfOff"))
      : md?.kind ? t(`plan.media.${md.kind}`) : t("plan.media.file");
    body = <>
      <div className="item-title"><span>{r.title}</span>{auto}</div>
      <div className="item-meta">{what}{md?.source === "ct" ? ` · ${t("plan.fromCt")}` : ""}</div>
      {isPptx(r) && (
        <div className="match">
          <Segmented label={t("plan.pptMode")} value={pptMode(r)} onChange={(v) => { store.set("pptPrep", v); update(i, { pptMode: v }); }}
            items={[{ id: "images", label: t("plan.pptImages") }, { id: "pptx", label: "PowerPoint", title: t("plan.pptHint") }]} />
        </div>
      )}
      {r.error && <div className="match"><StatusBadge status="missing">{r.error}</StatusBadge></div>}
    </>;
  } else if (r.type === "song") {
    const st = rowStatus(r), doc = docByRel.get(r.rel);
    const docName = doc ? `${doc.library} / ${doc.name}` : "";
    const chip = st === "missing" ? <StatusBadge status="missing">{t("plan.notFound")}</StatusBadge>
      : st === "similar" ? <StatusBadge status="changed" icon="alert" title={r.rel}>{t("plan.similar", { name: docName })}</StatusBadge>
      : <StatusBadge status="synced" title={r.rel}>{st === "manual" ? t("plan.manualPick", { name: docName }) : docName}</StatusBadge>;
    const alts = (r.manual ? [] : r.match?.candidates || []).slice(0, 3);
    body = <>
      <div className="item-title"><span>{r.title}</span>{r.song?.arrangement && <Tag>{r.song.arrangement}</Tag>}{auto}</div>
      {sub && <div className="item-meta">{sub}</div>}
      {r.tech_note && <div className="item-meta" title={settings.embed_songs ? t("plan.techInNotes") : t("plan.techOnlyEmbed")}>
        {t("plan.tech", { note: r.tech_note.slice(0, 200) })}{!settings.embed_songs && <span className="subtle"> {t("plan.techOnlyEmbedShort")}</span>}</div>}
      <div className="match">
        {chip}<button type="button" className="linkbtn" onClick={() => setPicking(!picking)}>{t("plan.change")}</button>
        {alts.length > 0 && <><span className="subtle">{t("plan.also")}</span>
          {alts.map((c) => <button key={c.rel} type="button" className="linkbtn" onClick={() => update(i, { rel: c.rel, manual: true })}>{c.library} / {c.name}</button>)}</>}
      </div>
      {picking && (
        <div className="pick">
          <input className="sb-input" list="pl-docs" value={pickText} placeholder={t("plan.pickPh")} aria-label={t("plan.pickPh")} aria-invalid={pickError || undefined}
            autoFocus onChange={(e) => {
              setPickText(e.target.value);
              const d = docByLabel.get(e.target.value.trim());
              setPickError(false);
              if (d) { update(i, { rel: d.rel, manual: true }); setPicking(false); setPickText(""); }
            }}
            onKeyDown={(e) => { if (e.key === "Enter") setPickError(!docByLabel.get(pickText.trim())); }} />
          <Button title={t("plan.noneHint")} onClick={() => { update(i, { rel: "", manual: true }); setPicking(false); }}>{t("plan.none")}</Button>
          <datalist id="pl-docs">{library.docs.map((d) => <option key={d.rel} value={`${d.library}/${d.name}`} />)}</datalist>
        </div>
      )}
      {pickError && <span className="caption" style={{ color: "var(--danger)" }}>{t("plan.notInLibrary")}</span>}
    </>;
  } else {
    const color = r.auto === "skipped" ? "#ff9500" : r.type === "header" ? settings.header_color : settings.item_color;
    body = <>
      <div className="item-title"><span className="swatch" style={{ background: color }} /><span>{r.title || <span className="subtle">{t("plan.untitled")}</span>}</span></div>
      {(sub || r.note) && <div className="item-meta">{sub}{sub && r.note ? " · " : ""}{(r.note || "").slice(0, 160)}</div>}
      {macrosOn && (r.macros || []).length > 0 && (
        <div className="row tight">
          {(r.macros || []).map((m, j) => (
            <Checkbox key={j} className="macro-chip" checked={m.on} title={t("plan.macroHeader")} label={m.name}
              onChange={(on) => {
                const macros = (r.macros || []).map((x, k) => (k === j ? { ...x, on } : x));
                update(i, on && !r.include ? { macros, include: true, touched: true } : { macros }); // Makro braucht die Kopfzeile
              }} />
          ))}
        </div>
      )}
    </>;
  }
  return (
    <div className={`plan-item ${kind}${r.include ? "" : " is-off"}`}>
      <Checkbox checked={r.include} title={t("plan.includeHint")} label={<span className="ui-visually-hidden">{t("plan.includeHint")}</span>}
        onChange={(on) => update(i, { include: on, touched: true })} />
      <span className="time">{r.start || ""}</span>
      <div className="grow">{body}</div>
    </div>
  );
}
