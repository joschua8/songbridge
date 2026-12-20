// Synchronisieren in drei Schritten: ChurchTools -> Liederdatenbank -> ProPresenter, dann Duplikate aufräumen.
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Icon, StatusBadge } from "../../design-system/components";
import { Checkbox, ConfirmButton, EmptyState, Marked, Notice, Progress, StatTile, Tag, TwoColumnDiff, wordDiff } from "../../ui";
import { saveResponse } from "../api/client";
import { KEYS, useApi, useCt, useHandleLoginError } from "../api/hooks";
import type { DiffResponse, DiffRow, DupeFile, DupeGroup, DupesDeleteResult, DupesResponse, ImportState, ImportSummary, SyncPlan, WriteResult } from "../api/types";
import { collator, fmtDateTime } from "../../i18n";
import { Page } from "../Shell";
import { useApp, type PipeState, type ViewId } from "../store";
import { errText } from "./common";

type Step = "import" | "ppdiff" | "dupes";

export function SyncView() {
  const { t } = useTranslation();
  const app = useApp();
  const step: Step = (["import", "ppdiff", "dupes"] as ViewId[]).includes(app.view) ? (app.view as Step) : "import";
  const [visited, setVisited] = useState<Set<Step>>(new Set([step]));
  useEffect(() => setVisited((v) => (v.has(step) ? v : new Set([...v, step]))), [step]);
  return (
    <Page title={t("sync.title")} lead={t("sync.lead")} connection tabs={<Pipe step={step} />}>
      {visited.has("import") && <div hidden={step !== "import"}><ImportStep /></div>}
      {visited.has("ppdiff") && <div hidden={step !== "ppdiff"}><DiffStep active={step === "ppdiff"} /></div>}
      {visited.has("dupes") && <div hidden={step !== "dupes"}><DupesStep active={step === "dupes"} /></div>}
    </Page>
  );
}

function Pipe({ step }: { step: Step }) {
  const { t } = useTranslation();
  const app = useApp();
  const ct = useCt();
  const badge = (k: Step) => {
    const p: PipeState | undefined = k === "import" && !ct.loggedIn ? { todo: 0, text: t("sync.pipe.notLoggedIn"), tone: "todo" } : app.pipe[k];
    if (!p) return <Tag>{t(`sync.pipe.pending.${k}`)}</Tag>;
    return p.tone === "ok" ? <StatusBadge status="synced">{p.text}</StatusBadge> : p.tone === "todo" ? <StatusBadge status="changed" icon="alert">{p.text}</StatusBadge> : <Tag>{p.text}</Tag>;
  };
  const steps: Step[] = ["import", "ppdiff", "dupes"];
  return (
    <div className="pipe" role="tablist" aria-label={t("sync.steps")}>
      {steps.map((k, i) => (
        <PipeStep key={k} n={i + 1} k={k} active={step === k} badge={badge(k)} last={i === steps.length - 1} onClick={() => app.go(k)} />
      ))}
    </div>
  );
}

function PipeStep({ n, k, active, badge, last, onClick }: { n: number; k: Step; active: boolean; badge: React.ReactNode; last: boolean; onClick: () => void }) {
  const { t } = useTranslation();
  return (
    <>
      <button type="button" role="tab" aria-selected={active} className="pipe-step" onClick={onClick}>
        <span className="nm"><span className="pn">{n}</span>{t(`sync.pipe.${k}`)}</span>
        <small>{t(`sync.pipe.${k}Text`)}</small>
        {badge}
      </button>
      {!last && <span className="pipe-link" aria-hidden><Icon name="arrowRight" /></span>}
    </>
  );
}

// ------------------------------------------------------------------ 1 Lieder aus ChurchTools holen

type SyncFilter = "todo" | "new" | "changed" | "unchanged" | "missing" | "removed";
const SYNC_TONE: Record<SyncFilter, "info" | "ok" | "warn" | "danger" | undefined> = { todo: "info", new: "ok", changed: "warn", unchanged: undefined, missing: "warn", removed: "danger" };
const isTodo = (s: string) => s === "new" || s === "changed";

function ImportStep() {
  const { t } = useTranslation();
  const api = useApi();
  const app = useApp();
  const qc = useQueryClient();
  const ct = useCt();
  const loginError = useHandleLoginError();
  const [byCategory, setByCategory] = useState(false);
  const [plan, setPlan] = useState<SyncPlan | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState("");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [del, setDel] = useState<Set<string>>(new Set());
  const [filter, setFilter] = useState<SyncFilter>("todo");
  const [q, setQ] = useState("");
  const [running, setRunning] = useState(false);
  const [log, setLog] = useState<string[]>([]);
  const [summary, setSummary] = useState<ImportSummary | null>(null);
  const [startError, setStartError] = useState("");
  const [after, setAfter] = useState(false);
  const polling = useRef(false);
  const planRef = useRef<SyncPlan | null>(null);
  planRef.current = plan;
  const logBox = useRef<HTMLDivElement>(null);

  const { setPipe } = app;
  useEffect(() => {
    if (plan) {
      const n = plan.counts.new + plan.counts.changed;
      setPipe("import", { todo: n, text: n ? t("sync.pipe.toLoad", { count: n }) : t("sync.pipe.upToDate"), tone: n ? "todo" : "ok" });
    } else if (summary && !summary.error) setPipe("import", { todo: 0, text: t("sync.pipe.loaded", { count: summary.downloaded }), tone: "ok" });
    else setPipe("import", undefined);
  }, [plan, summary, setPipe, t]);

  const poll = useCallback(async () => {
    if (polling.current) return;
    polling.current = true;
    let next = 0;
    try {
      for (;;) {
        const st = await api.json<ImportState>(`/api/import?since=${next}`);
        if (next === 0 && (st.log.length || st.running)) setLog([]);
        if (st.log.length) setLog((l) => [...l, ...st.log]);
        next = st.next;
        setRunning(st.running);
        if (!st.running) {
          setSummary(st.summary);
          if (st.summary) {
            await qc.invalidateQueries({ queryKey: KEYS.songs });
            app.bumpSync();
            if (planRef.current) setAfter(true); // Stand hat sich geändert -> neu prüfen lassen
            setPlan(null);
            setSel(new Set());
            setDel(new Set());
          }
          break;
        }
        await new Promise((r) => setTimeout(r, 700));
      }
    } catch { /* nächster Versuch beim nächsten Import */ } finally { polling.current = false; }
  }, [api, qc, app]);
  useEffect(() => { void poll(); }, [poll]); // falls noch ein Import läuft
  useEffect(() => { const el = logBox.current; if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 80) el.scrollTop = el.scrollHeight; }, [log]);

  const check = async () => {
    setChecking(true);
    setCheckError("");
    setAfter(false);
    try {
      const p = await api.json<SyncPlan>("/api/import/diff", { method: "POST", body: { byCategory } });
      const todo = new Set(p.items.filter((it) => isTodo(it.status)).map((it) => it.rel));
      setPlan(p);
      setSel(todo);
      setDel(new Set());
      setFilter(todo.size ? "todo" : "unchanged");
    } catch (err) {
      loginError(err);
      setCheckError(errText(err));
    }
    setChecking(false);
  };

  const start = async (body: object) => {
    setStartError("");
    try {
      await api.json("/api/import", { method: "POST", body });
      setLog([]);
      setSummary(null);
      setRunning(true);
      void poll();
    } catch (err) {
      loginError(err);
      setStartError(errText(err));
    }
  };

  type R = { kind: string; title: string; sub: string; rel: string; link?: string; arrangement?: string };
  const rows: R[] = useMemo(() => {
    if (!plan) return [];
    let list: R[];
    if (filter === "missing") list = plan.missing.map((m) => ({ kind: "missing", title: m.titel, sub: [m.kategorie, m.autor].filter(Boolean).join(" · "), rel: "", link: m.link }));
    else if (filter === "removed") list = plan.removed.map((r) => ({ kind: "removed", title: r.title, sub: r.rel, rel: r.rel, arrangement: r.arrangement }));
    else {
      const fn = { todo: (s: string) => isTodo(s), new: (s: string) => s === "new", changed: (s: string) => s === "changed", unchanged: (s: string) => s === "unchanged" || s === "unknown" }[filter];
      list = plan.items.filter((it) => fn(it.status)).map((it) => ({ kind: it.status, title: it.title, rel: it.rel, arrangement: it.arrangement, sub: [it.rel, it.reason].filter(Boolean).join(" · ") }));
    }
    const query = q.trim().toLowerCase();
    if (query) list = list.filter((r) => `${r.title} ${r.sub}`.toLowerCase().includes(query));
    const c = collator();
    return list.sort((a, b) => c.compare(a.title, b.title));
  }, [plan, filter, q]);

  const selectShown = (on: boolean) => {
    const s = new Set(sel), d = new Set(del);
    rows.forEach((r) => { if (r.kind === "missing") return; const set = r.kind === "removed" ? d : s; if (on) set.add(r.rel); else set.delete(r.rel); });
    setSel(s);
    setDel(d);
  };

  if (!ct.loggedIn) {
    return <div className="card"><EmptyState icon="sync" title={t("sync.notLoggedIn")} action={<Button onClick={() => app.go("settings")}>{t("common.toSettings")}</Button>}>{t("sync.notLoggedInText")}</EmptyState></div>;
  }
  const c = plan?.counts;
  const n: Record<SyncFilter, number> = c ? { todo: c.new + c.changed, new: c.new, changed: c.changed, unchanged: c.unchanged + c.unknown, missing: c.missing, removed: c.removed }
    : { todo: 0, new: 0, changed: 0, unchanged: 0, missing: 0, removed: 0 };
  const badge = (kind: string) => ({
    new: <StatusBadge status="synced" icon="plus">{t("sync.i.new")}</StatusBadge>, changed: <StatusBadge status="changed">{t("sync.i.changed")}</StatusBadge>,
    unchanged: <Tag icon="check">{t("sync.i.current")}</Tag>, unknown: <Tag icon="check" title={t("sync.i.unknownHint")}>{t("sync.i.unknown")}</Tag>,
    missing: <StatusBadge status="missing">{t("sync.i.noSng")}</StatusBadge>, removed: <StatusBadge status="missing" icon="trash">{t("sync.i.removed")}</StatusBadge>,
  }[kind]);
  const lineClass = (line: string) => (/FEHLER|ERROR|Abbruch|Unerwarteter|Unexpected/.test(line) ? "e" : /HINWEIS|NOTE|GELÖSCHT|DELETED/.test(line) ? "w" : /^Fertig|^Done|Angemeldet|Logged in|\] NEU|\] NEW/.test(line) ? "o" : "");
  const m = log.join("\n").match(/\[(\d+)\/(\d+)\][^[]*$/);
  const progress = summary && !summary.error ? 100 : m ? (100 * Number(m[1])) / Number(m[2]) : 0;

  return (
    <div className="stack-lg">
      <div className="page-head">
        <div className="page-title"><h2 style={{ font: "var(--text-heading)" }}>{t("sync.import.title")}</h2><p>{t("sync.import.lead")}</p></div>
        <div className="row">
          <Checkbox checked={byCategory} onChange={setByCategory} label={t("sync.import.byCategory")} title={t("sync.import.byCategoryHint")} />
          <Button icon="refresh" disabled={checking || running} onClick={check}>{checking ? t("sync.import.checking") : t("sync.import.check")}</Button>
        </div>
      </div>
      {plan && (
        <div className="stats">
          {(Object.keys(n) as SyncFilter[]).map((k) => <StatTile key={k} value={n[k]} label={t(`sync.import.f.${k}`)} tone={SYNC_TONE[k]} active={filter === k} onClick={() => setFilter(k)} />)}
        </div>
      )}
      <div className="sync-grid">
        <div className="panel">
          <div className="toolbar">
            <input className="sb-input" type="search" value={q} placeholder={t("sync.filter")} aria-label={t("sync.filter")} onChange={(e) => setQ(e.target.value)} />
            <span className="spacer" />
            {filter !== "missing" && <><Button onClick={() => selectShown(true)}>{t("common.selectShown")}</Button><Button variant="quiet" onClick={() => selectShown(false)}>{t("common.unselectShown")}</Button></>}
          </div>
          <div className="rows">
            {checkError ? <div className="panel-pad"><Notice kind="error">{checkError}</Notice></div>
              : checking ? <p className="list-empty">{t("sync.import.asking")}</p>
              : !plan ? <p className="list-empty">{after ? t("sync.import.after") : t("sync.import.none")}</p>
              : rows.length ? (
                <ul className="list">
                  {rows.map((r) => {
                    const selectable = r.kind !== "missing";
                    const set = r.kind === "removed" ? del : sel;
                    return (
                      <li key={`${r.kind}:${r.rel || r.title}`} className="check-row">
                        {selectable ? <Checkbox checked={set.has(r.rel)} title={r.kind === "removed" ? t("sync.import.deleteLocal") : t("sync.import.download")}
                          label={<span className="ui-visually-hidden">{r.title}</span>}
                          onChange={(on) => { const next = new Set(set); if (on) next.add(r.rel); else next.delete(r.rel); if (r.kind === "removed") setDel(next); else setSel(next); }} /> : <span style={{ width: 18 }} />}
                        <span className="grow" style={{ flex: 1, minWidth: 0, display: "grid", gap: 2 }}>
                          <span className="item-title"><span>{r.title}</span>{r.arrangement && <Tag>{r.arrangement}</Tag>}</span>
                          {r.sub && <span className="item-meta">{r.sub}</span>}
                        </span>
                        <span className="row tight">{badge(r.kind)}{r.link && <a href={r.link} target="_blank" rel="noopener noreferrer" className="linkbtn">{t("common.open")}</a>}</span>
                      </li>
                    );
                  })}
                </ul>
              ) : <p className="list-empty">{filter === "todo" ? t("sync.import.allCurrent") : t("common.noEntries")}</p>}
          </div>
          <div className="actionbar">
            <Button variant="primary" icon="download" disabled={!(sel.size || del.size) || running || !plan} onClick={() => start({ only: [...sel], delete: [...del] })}>
              {running ? t("sync.import.running") : sel.size || del.size ? [sel.size ? t("sync.import.downloadN", { count: sel.size }) : "", del.size ? t("sync.import.deleteN", { count: del.size }) : ""].filter(Boolean).join(" · ") : t("sync.import.nothing")}
            </Button>
            <ConfirmButton disabled={running || !plan?.items.length} title={t("sync.import.forceHint")} confirm={t("sync.import.forceConfirm", { count: plan?.items.length ?? 0 })}
              onConfirm={() => start({ force: true, delete: [...del] })}>{t("sync.import.force")}</ConfirmButton>
            {plan && <span className="caption">{t("sync.import.info", { count: plan.counts.songs, time: fmtDateTime(plan.checked * 1000, { hour: "2-digit", minute: "2-digit" }) })}</span>}
          </div>
        </div>
        <div className="card">
          <h2>{t("sync.import.progress")}</h2>
          <Progress value={progress} label={t("sync.import.progress")} />
          {startError && <Notice kind="error">{startError}</Notice>}
          {summary && (summary.error ? <Notice kind="error">{summary.error}</Notice> : (
            <Notice kind={summary.failed.length ? "warn" : "ok"}
              action={summary.missing ? <Button onClick={() => { app.setLibFilter("missing"); app.showSong(null); }}>{t("sync.import.showMissing")}</Button> : undefined}>
              {t("sync.import.summary", { downloaded: summary.downloaded, skipped: summary.skipped, missing: summary.missing, failed: summary.failed.length })}
              {summary.deleted ? ` · ${t("sync.import.deleted", { count: summary.deleted })}` : ""}
            </Notice>
          ))}
          <div className="import-log" ref={logBox}>
            {log.length ? log.map((l, i) => <div key={i} className={lineClass(l)}>{l || "\u00a0"}</div>) : <span className="subtle">{t("sync.import.noLog")}</span>}
          </div>
          <p className="caption">{t("sync.import.footer")}</p>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 2 Abgleich mit ProPresenter

type DiffFilter = "todo" | "db_only" | "different" | "same" | "pp_only";
const DIFF_FN: Record<DiffFilter, (r: DiffRow) => boolean> = {
  todo: (r) => r.status === "db_only" || r.status === "different" || r.status === "error",
  db_only: (r) => r.status === "db_only", different: (r) => r.status === "different", same: (r) => r.status === "same", pp_only: (r) => r.status === "pp_only",
};
const DIFF_TONE: Record<DiffFilter, "info" | "ok" | "warn" | "danger" | undefined> = { todo: "info", db_only: "warn", different: "danger", same: "ok", pp_only: undefined };

function useStaleLoader(active: boolean, load: () => Promise<void>) {
  const app = useApp();
  const loadedFor = useRef(-1);
  useEffect(() => {
    if (!active || loadedFor.current === app.syncEpoch) return;
    loadedFor.current = app.syncEpoch;
    void load();
  }, [active, app.syncEpoch, load]);
}

function SettingsHint({ error, needsSettings }: { error: string; needsSettings: boolean }) {
  const { t } = useTranslation();
  const app = useApp();
  return <Notice kind={needsSettings ? "warn" : "error"} action={needsSettings ? <Button onClick={() => app.go("settings")}>{t("common.toSettings")}</Button> : undefined}>{error}</Notice>;
}

function DiffStep({ active }: { active: boolean }) {
  const { t } = useTranslation();
  const api = useApi();
  const app = useApp();
  const qc = useQueryClient();
  const [data, setData] = useState<DiffResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{ text: string; settings: boolean } | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [filter, setFilter] = useState<DiffFilter>("todo");
  const [q, setQ] = useState("");
  const [result, setResult] = useState<React.ReactNode>(null);
  const { setPipe } = app;

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const d = await api.json<DiffResponse>("/api/pp/diff");
      setData(d);
      setSel((old) => {
        const ids = new Set(d.rows.map((r) => r.id));
        const keep = new Set([...old].filter((id) => ids.has(id)));
        if (!keep.size) d.rows.filter((r) => r.status === "db_only").forEach((r) => keep.add(r.id));
        return keep;
      });
    } catch (err) {
      setData(null);
      setError({ text: errText(err), settings: Boolean((err as { data?: { needsSettings?: boolean } }).data?.needsSettings) });
    }
    setLoading(false);
  }, [api]);
  useStaleLoader(active, load);

  useEffect(() => {
    if (!data) return setPipe("ppdiff", undefined);
    const n = data.rows.filter(DIFF_FN.todo).length;
    setPipe("ppdiff", { todo: n, text: n ? t("sync.pipe.diffs", { count: n }) : t("sync.pipe.inSync"), tone: n ? "todo" : "ok" });
  }, [data, setPipe, t]);

  const rows = useMemo(() => {
    const query = q.trim().toLowerCase();
    return (data?.rows ?? []).filter(DIFF_FN[filter]).filter((r) => !query || `${r.title} ${r.pp?.file ?? ""}`.toLowerCase().includes(query));
  }, [data, filter, q]);
  const chosen = (data?.rows ?? []).filter((r) => sel.has(r.id));
  const nNew = chosen.filter((r) => r.status === "db_only").length, nDiff = chosen.filter((r) => r.status === "different").length;
  const selectable = (r: DiffRow) => r.status === "db_only" || r.status === "different";

  const write = async (overwrite: boolean) => {
    const ids = chosen.filter((r) => r.status === (overwrite ? "different" : "db_only")).map((r) => r.id);
    setResult(<Notice>{t("sync.diff.writing")}</Notice>);
    try {
      const res = await api.json<WriteResult>("/api/pp/write", { method: "POST", body: { ids, overwrite } });
      setSel((s) => new Set([...s].filter((id) => !ids.includes(id))));
      setResult(
        <Notice kind={res.failed.length ? "warn" : "ok"}>
          {t("sync.diff.written", { count: res.written.length, dir: res.dir })} {res.backup ? t("sync.diff.backup", { dir: res.backup }) : ""}
          {res.failed.length > 0 && <ul>{res.failed.map((f, i) => <li key={i}>{f}</li>)}</ul>}
        </Notice>,
      );
      await qc.invalidateQueries({ queryKey: KEYS.library });
      app.bumpSync(); // lädt den Abgleich neu, Duplikate beim nächsten Öffnen
    } catch (err) {
      setResult(<Notice kind="error">{errText(err)}</Notice>);
    }
  };
  const zip = async () => {
    setResult(<Notice>{t("sync.diff.zipping")}</Notice>);
    try {
      const res = await api.file("/api/export", { method: "POST", body: { ids: chosen.map((r) => r.id) } });
      const { name } = await saveResponse(res, `ProPresenter-Lieder (${chosen.length}).zip`);
      setResult(<Notice kind="ok">{t("common.downloaded", { name })}</Notice>);
    } catch (err) {
      setResult(<Notice kind="error">{errText(err)}</Notice>);
    }
  };

  const badge = (r: DiffRow) => ({
    db_only: <StatusBadge status="missing">{t("sync.diff.b.db_only")}</StatusBadge>, different: <StatusBadge status="changed">{t("sync.diff.b.different")}</StatusBadge>,
    same: <StatusBadge status="synced">{t("sync.diff.b.same")}</StatusBadge>, pp_only: <Tag>{t("sync.diff.b.pp_only")}</Tag>, error: <StatusBadge status="missing">{t("common.error")}</StatusBadge>,
  }[r.status]);

  return (
    <div className="stack-lg">
      <div className="page-head">
        <div className="page-title"><h2 style={{ font: "var(--text-heading)" }}>{t("sync.diff.title")}</h2>
          <p>{data ? <>{t("sync.diff.dir")} <code>{data.dir}</code> · <button type="button" className="linkbtn" onClick={() => app.go("settings")}>{t("common.change")}</button></> : t("sync.diff.lead")}</p></div>
        <Button icon="refresh" disabled={loading} onClick={load}>{t("sync.diff.check")}</Button>
      </div>
      {error && <SettingsHint error={error.text} needsSettings={error.settings} />}
      {data && (
        <div className="stats">
          {(Object.keys(DIFF_FN) as DiffFilter[]).map((k) => <StatTile key={k} value={data.rows.filter(DIFF_FN[k]).length} label={t(`sync.diff.f.${k}`)} tone={DIFF_TONE[k]} active={filter === k} onClick={() => setFilter(k)} />)}
        </div>
      )}
      <div className="panel">
        <div className="toolbar">
          <input className="sb-input" type="search" value={q} placeholder={t("sync.filter")} aria-label={t("sync.filter")} onChange={(e) => setQ(e.target.value)} />
          <span className="spacer" />
          <Button onClick={() => setSel(new Set([...sel, ...rows.filter(selectable).map((r) => r.id)]))}>{t("common.selectShown")}</Button>
          <Button variant="quiet" onClick={() => setSel(new Set([...sel].filter((id) => !rows.some((r) => r.id === id))))}>{t("common.unselectShown")}</Button>
        </div>
        <div className="rows">
          {loading ? <p className="list-empty">{t("sync.diff.comparing")}</p> : rows.length ? (
            <ul className="list">
              {rows.map((r) => (
                <li key={`${r.status}:${r.id || r.title}:${r.pp?.file ?? ""}`} className="check-row">
                  {selectable(r) ? <Checkbox checked={sel.has(r.id)} label={<span className="ui-visually-hidden">{r.title}</span>}
                    onChange={(on) => { const s = new Set(sel); if (on) s.add(r.id); else s.delete(r.id); setSel(s); }} /> : <span style={{ width: 18 }} />}
                  <span style={{ flex: 1, minWidth: 0, display: "grid", gap: 2 }}>
                    <span className="item-title"><span>{r.title}</span></span>
                    <span className="item-meta">{[
                      r.id ? t("sync.diff.db", { id: r.id }) + (r.manual ? ` ${t("sync.diff.uploaded")}` : "") : "",
                      r.pp ? t("sync.diff.pp", { file: r.pp.file, date: fmtDateTime(r.pp.modified * 1000, { dateStyle: "short" }) }) : r.proName ? t("sync.diff.becomes", { name: r.proName }) : "",
                      r.note ?? "",
                    ].filter(Boolean).join(" · ")}</span>
                    {r.status === "different" && (r.onlyDb.length > 0 || r.onlyPp.length > 0) && (
                      <TwoColumnDiff left={r.onlyDb} right={r.onlyPp} leftTitle={t("sync.diff.onlyDb")} rightTitle={t("sync.diff.onlyPp")} />
                    )}
                  </span>
                  {badge(r)}
                </li>
              ))}
            </ul>
          ) : data && <p className="list-empty">{filter === "todo" ? t("sync.diff.allSynced") : t("common.noEntries")}</p>}
        </div>
        <div className="actionbar">
          <Button variant="primary" disabled={!nNew} onClick={() => write(false)}>{nNew ? t("sync.diff.writeN", { count: nNew }) : t("sync.diff.write")}</Button>
          <ConfirmButton variant="danger" disabled={!nDiff} confirm={t("sync.diff.overwriteConfirm")} onConfirm={() => write(true)}>
            {nDiff ? t("sync.diff.overwriteN", { count: nDiff }) : t("sync.diff.overwrite")}</ConfirmButton>
          <Button icon="download" disabled={!chosen.length} onClick={zip}>{t("sync.diff.zip")}</Button>
          {chosen.length > 0 && <span className="caption">{t("common.selectedN", { count: chosen.length })}</span>}
        </div>
      </div>
      {result}
      <p className="caption">{t("sync.diff.footer")}</p>
    </div>
  );
}

// ------------------------------------------------------------------ 3 Duplikate

function DupesStep({ active }: { active: boolean }) {
  const { t } = useTranslation();
  const api = useApi();
  const app = useApp();
  const [data, setData] = useState<DupesResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{ text: string; settings: boolean } | null>(null);
  const [all, setAll] = useState(false);
  const [q, setQ] = useState("");
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [fold, setFold] = useState(false);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [result, setResult] = useState<React.ReactNode>(null);
  const [deleting, setDeleting] = useState(false);
  const { setPipe } = app;

  const load = useCallback(async (allLibs = all) => {
    setLoading(true);
    setError(null);
    try {
      const d = await api.json<DupesResponse>(`/api/pp/duplicates${allLibs ? "?all=1" : ""}`);
      const paths = new Set(d.groups.flatMap((g) => g.files.map((f) => f.path)));
      setSel((s) => new Set([...s].filter((p) => paths.has(p))));
      setData(d);
    } catch (err) {
      setData(null);
      setError({ text: errText(err), settings: Boolean((err as { data?: { needsSettings?: boolean } }).data?.needsSettings) });
    }
    setLoading(false);
  }, [api, all]);
  useStaleLoader(active, load);

  useEffect(() => {
    if (!data) return setPipe("dupes", undefined);
    const n = data.groups.length;
    setPipe("dupes", { todo: 0, text: n ? t("sync.pipe.dupes", { count: n }) : t("sync.pipe.noDupes"), tone: n ? "todo" : "ok" });
  }, [data, setPipe, t]);

  const groups = useMemo(() => {
    const query = q.trim().toLowerCase();
    return (data?.groups ?? []).filter((g) => (!query || `${g.title} ${g.files.map((f) => f.file).join(" ")}`.toLowerCase().includes(query)) && (!onlyDiff || g.status !== "identical"));
  }, [data, q, onlyDiff]);
  const files = (data?.groups ?? []).flatMap((g) => g.files.filter((f) => !f.keep));
  const extra = (data?.groups ?? []).reduce((n, g) => n + g.files.length - 1, 0);
  const selectWhere = (fn: (f: DupeFile) => boolean) => setSel(new Set([...sel, ...groups.flatMap((g) => g.files.filter((f) => !f.keep && fn(f)).map((f) => f.path))]));
  const wholeSongs = (data?.groups ?? []).filter((g) => g.files.every((f) => sel.has(f.path))).length;

  const remove = async () => {
    if (!data) return;
    setDeleting(true);
    try {
      // je gelöschter Datei: welche Datei der Gruppe bleibt (für den Abgleich – das Lied gilt dann als vorhanden)
      const aliases: { deleted: string; kept: string }[] = [];
      for (const g of data.groups) {
        const kept = g.files.find((f) => f.keep && !sel.has(f.path)) || g.files.find((f) => !sel.has(f.path));
        if (kept) g.files.forEach((f) => { if (sel.has(f.path)) aliases.push({ deleted: f.path, kept: kept.path }); });
      }
      const res = await api.json<DupesDeleteResult>("/api/pp/duplicates/delete", { method: "POST", body: { paths: [...sel], aliases } });
      setSel(new Set());
      setResult(
        <Notice kind={res.failed.length ? "warn" : "ok"}>
          {t("sync.dupes.deleted", { count: res.moved.length, dir: res.backup })}
          {res.failed.length > 0 && <ul>{res.failed.map((f, i) => <li key={i}>{f}</li>)}</ul>}
        </Notice>,
      );
      app.bumpSync();
    } catch (err) {
      setResult(<Notice kind="error">{errText(err)}</Notice>);
    }
    setDeleting(false);
  };

  const status = (s?: string) => s === "identical" ? <StatusBadge status="synced" title={t("sync.dupes.identicalHint")}>{t("sync.dupes.identical")}</StatusBadge>
    : s === "layout" ? <StatusBadge status="changed" title={t("sync.dupes.layoutHint")}>{t("sync.dupes.layout")}</StatusBadge>
    : s === "text" ? <StatusBadge status="missing">{t("sync.dupes.text")}</StatusBadge> : null;

  return (
    <div className="stack-lg">
      <div className="page-head">
        <div className="page-title"><h2 style={{ font: "var(--text-heading)" }}>{t("sync.dupes.title")}</h2>
          <p>{data ? <>{t("sync.dupes.searched")} {data.dirs.map((d, i) => <code key={i} title={d.path}>{i ? ", " : ""}{d.library}</code>)} · <button type="button" className="linkbtn" onClick={() => app.go("settings")}>{t("sync.dupes.changeLib")}</button></> : t("sync.dupes.lead")}</p></div>
        <div className="row">
          <Checkbox checked={all} onChange={(on) => { setAll(on); void load(on); }} label={t("sync.dupes.allLibs")} />
          <Button icon="refresh" disabled={loading} onClick={() => load()}>{t("sync.dupes.search")}</Button>
        </div>
      </div>
      {error && <SettingsHint error={error.text} needsSettings={error.settings} />}
      {data && (
        <div className="stats">
          <StatTile value={data.groups.length} label={t("sync.dupes.s.groups")} tone="info" />
          <StatTile value={extra} label={t("sync.dupes.s.extra")} tone="warn" />
          <StatTile value={files.filter((f) => f.status === "identical").length} label={t("sync.dupes.s.identical")} tone="ok" />
          <StatTile value={files.filter((f) => f.status === "text").length} label={t("sync.dupes.s.text")} tone="danger" />
        </div>
      )}
      <div className="panel">
        <div className="toolbar">
          <input className="sb-input" type="search" value={q} placeholder={t("sync.filter")} aria-label={t("sync.filter")} onChange={(e) => setQ(e.target.value)} />
          <span className="spacer" />
          <Checkbox checked={onlyDiff} onChange={setOnlyDiff} label={t("sync.dupes.onlyDiff")} />
          <Checkbox checked={fold} onChange={setFold} label={t("sync.dupes.fold")} title={t("sync.dupes.foldHint")} />
          <Button title={t("sync.dupes.selIdentHint")} onClick={() => selectWhere((f) => f.status === "identical")}>{t("sync.dupes.selIdent")}</Button>
          <Button onClick={() => selectWhere(() => true)}>{t("sync.dupes.selAll")}</Button>
          <Button variant="quiet" onClick={() => setSel(new Set())}>{t("sync.dupes.selNone")}</Button>
        </div>
        <div className="rows">
          {loading ? <p className="list-empty">{t("sync.dupes.searching")}</p> : groups.length ? groups.map((g) => (
            <DupeGroupView key={g.title + g.files[0]?.path} g={g} fold={fold} sel={sel} setSel={setSel} status={status} />
          )) : data && <p className="list-empty">{data.groups.length ? t("sync.dupes.noMatch") : t("sync.dupes.none")}</p>}
        </div>
        <div className="actionbar">
          <ConfirmButton variant="danger" icon="trash" disabled={!sel.size || deleting} timeout={5000}
            confirm={wholeSongs ? t("sync.dupes.confirmWhole", { count: wholeSongs }) : t("sync.dupes.confirm", { count: sel.size })} onConfirm={remove}>
            {sel.size ? t("sync.dupes.deleteN", { count: sel.size }) : t("sync.dupes.delete")}</ConfirmButton>
          {sel.size > 0 && <span className="caption">{t("common.selectedN", { count: sel.size })}</span>}
        </div>
      </div>
      {result}
      <p className="caption">{t("sync.dupes.footer")}</p>
    </div>
  );
}

function DupeGroupView({ g, fold, sel, setSel, status }: { g: DupeGroup; fold: boolean; sel: Set<string>; setSel: (s: Set<string>) => void; status: (s?: string) => React.ReactNode }) {
  const { t } = useTranslation();
  const keep = g.files.find((f) => f.keep);
  return (
    <div className="dupe-group">
      <h3>{g.title} <Tag>{t("sync.dupes.files", { count: g.files.length })}</Tag> {status(g.status)}</h3>
      {g.files.map((f) => (
        <div key={f.path} className="dupe-file">
          <Checkbox checked={sel.has(f.path)} label={<span className="ui-visually-hidden">{f.file}</span>}
            onChange={(on) => { const s = new Set(sel); if (on) s.add(f.path); else s.delete(f.path); setSel(s); }} />
          <div style={{ minWidth: 0 }}>
            <div className="item-title"><span>{f.file}</span></div>
            <div className="item-meta">
              {t("sync.dupes.meta", { library: f.library, date: fmtDateTime(f.modified * 1000), slides: f.slides, lines: f.lines, kb: Math.max(1, Math.round(f.size / 1024)) })}
              {f.error && <span style={{ color: "var(--danger)" }}> · {f.error}</span>}
            </div>
            {!f.keep && keep && (f.status === "identical"
              ? <details className="item-meta" style={{ marginTop: 4 }}><summary>{t("sync.dupes.showAnyway")}</summary><SideBySide keep={keep} f={f} fold={fold} /></details>
              : <SideBySide keep={keep} f={f} fold={fold} />)}
          </div>
          <div>{f.keep ? <StatusBadge status="synced" title={t("sync.dupes.keepHint")}>{t("sync.dupes.keep")}</StatusBadge> : status(f.status)}</div>
        </div>
      ))}
    </div>
  );
}

function SideBySide({ keep, f, fold }: { keep: DupeFile; f: DupeFile; fold: boolean }) {
  const { t } = useTranslation();
  const metaKeys: [string, (x: DupeFile) => string][] = [
    [t("sync.dupes.slides"), (x) => String(x.slides)], [t("sync.dupes.arrangement"), (x) => (x.arrangement || []).join(" · ") || "–"],
    ...Object.keys(keep.format || {}).map((k) => [k, (x: DupeFile) => ([] as unknown[]).concat((x.format || {})[k] ?? "–").join(", ")] as [string, (x: DupeFile) => string]),
  ];
  const pairs = f.pairs || [];
  const near = (i: number) => pairs.slice(Math.max(0, i - 2), i + 3).some((p) => p.op !== "same");
  const body: React.ReactNode[] = [];
  let hidden = 0;
  const flush = (key: string) => { if (hidden) { body.push(<tr key={`f${key}`} className="fold"><td colSpan={2}>{t("sync.dupes.folded", { count: hidden })}</td></tr>); hidden = 0; } };
  pairs.forEach((p, i) => {
    if (fold && p.op === "same" && !near(i)) { hidden++; return; }
    flush(String(i));
    const row = (p.l || p.r)!;
    if (row.k === "slide") { body.push(<tr key={i} className="slide"><td /><td /></tr>); return; }
    const cls = row.k === "group" ? "group" : "";
    if (p.op === "same") body.push(<tr key={i} className={cls}><td>{p.l?.text}</td><td>{p.r?.text}</td></tr>);
    else if (p.op === "change") {
      const [l, r] = wordDiff(p.l?.text ?? "", p.r?.text ?? "");
      body.push(<tr key={i} className={cls}><td className="chg"><Marked parts={l} /></td><td className="chg"><Marked parts={r} /></td></tr>);
    } else if (p.op === "del") body.push(<tr key={i} className={cls}><td className="del">{p.l?.text || t("sync.dupes.slideBreak")}</td><td /></tr>);
    else body.push(<tr key={i} className={cls}><td /><td className="add">{p.r?.text || t("sync.dupes.slideBreak")}</td></tr>);
  });
  flush("end");
  return (
    <div className="sbs">
      <table>
        <colgroup><col style={{ width: "50%" }} /><col style={{ width: "50%" }} /></colgroup>
        <thead><tr><th>{keep.file} <StatusBadge status="synced">{t("sync.dupes.keep")}</StatusBadge></th><th>{f.file}</th></tr></thead>
        <tbody>
          {metaKeys.map(([label, get]) => {
            const l = get(keep), r = get(f), d = l !== r ? "diffv" : undefined;
            return <tr key={label} className="meta"><td className={d}><b>{label}:</b> {l}</td><td className={d}><b>{label}:</b> {r}</td></tr>;
          })}
        </tbody>
      </table>
      <div className="scroll">
        <table><colgroup><col style={{ width: "50%" }} /><col style={{ width: "50%" }} /></colgroup><tbody>{body}</tbody></table>
      </div>
    </div>
  );
}
