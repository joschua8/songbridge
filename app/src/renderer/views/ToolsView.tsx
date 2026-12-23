// Werkzeuge: Folien in Bilder, PowerPoint für ProPresenter, Video laden, Schriften prüfen und ersetzen.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Button, StatusBadge, TextField } from "../../design-system/components";
import { ConfirmButton, Dropzone, Notice, Progress, Select, Spinner, Switch } from "../../ui";
import { ApiError, headerJson, saveResponse } from "../api/client";
import { KEYS, useApi } from "../api/hooks";
import type { FontFixResult, FontScan, FontsResponse, ToolInfo, YoutubeJob } from "../api/types";
import { collator } from "../../i18n";
import { Page } from "../Shell";
import { errText } from "./common";

/** Fehler eines Werkzeugs: fehlt der Endpunkt in dieser Version, steht dort „noch nicht verfügbar“. */
function useToolError() {
  const { t } = useTranslation();
  return (err: unknown): ReactNode => err instanceof ApiError && err.notAvailable
    ? <Notice>{t("tools.na")}</Notice> : <Notice kind="error">{errText(err)}</Notice>;
}

export function ToolsView() {
  const { t } = useTranslation();
  const api = useApi();
  const info = useQuery({ queryKey: KEYS.toolInfo, queryFn: () => api.json<ToolInfo>("/api/tools/info") });
  return (
    <Page title={t("tools.title")} lead={t("tools.lead")}>
      <div className="tools">
        <SlidesTool info={info.data} />
        <YoutubeTool info={info.data} failed={info.isError} />
        <PptxTool />
        <FontsTool />
      </div>
    </Page>
  );
}

function SlidesTool({ info }: { info?: ToolInfo }) {
  const { t } = useTranslation();
  const api = useApi();
  const fail = useToolError();
  const [file, setFile] = useState<File | null>(null);
  const [out, setOut] = useState<"zip" | "pro">("zip");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<ReactNode>(null);
  const run = async () => {
    if (!file) return;
    setBusy(true);
    setRes(<Spinner>{t("tools.slides.busy")}</Spinner>);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("output", out);
      const r = await api.file("/api/tools/slides", { method: "POST", form: fd });
      const { name } = await saveResponse(r, file.name.replace(/\.[^.]+$/, "") + (out === "pro" ? ".pro" : ".zip"));
      setRes(<Notice kind="ok">{t("tools.done", { name })}</Notice>);
    } catch (err) { setRes(fail(err)); }
    setBusy(false);
  };
  return (
    <section className="card">
      <h2>{t("tools.slides.title")}</h2>
      <p className="card-lead">{t("tools.slides.lead")}</p>
      <Dropzone accept=".pdf,.pptx,.ppt,.key" onFiles={(f) => { setFile(f[0]); setRes(null); }}>
        {file ? <><b>{file.name}</b> · {(file.size / 1048576).toFixed(1)} MB</> : <><b>{t("tools.dropFile")}</b> {t("tools.slides.types")}</>}
      </Dropzone>
      <div className="row" style={{ alignItems: "end" }}>
        <Select label={t("tools.slides.output")} value={out} onChange={(e) => setOut(e.target.value as "zip" | "pro")}>
          <option value="zip">{t("tools.slides.zip")}</option>
          <option value="pro">{t("tools.slides.pro")}</option>
        </Select>
        <Button disabled={!file || busy} onClick={run}>{t("tools.slides.go")}</Button>
      </div>
      {info && !info.soffice && <p className="caption">{t("tools.slides.needsLibreOffice")}</p>}
      {res}
    </section>
  );
}

function YoutubeTool({ info, failed }: { info?: ToolInfo; failed: boolean }) {
  const { t } = useTranslation();
  const api = useApi();
  const fail = useToolError();
  const [url, setUrl] = useState("");
  const [mode, setMode] = useState("video");
  const [quality, setQuality] = useState("best");
  const [job, setJob] = useState<YoutubeJob | null>(null);
  const [res, setRes] = useState<ReactNode>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setInterval>>(undefined);
  useEffect(() => () => clearInterval(timer.current), []);
  const ok = Boolean(info?.ytdlp);

  const run = async () => {
    if (!url.trim()) { setRes(<Notice kind="warn">{t("tools.yt.noUrl")}</Notice>); return; }
    clearInterval(timer.current);
    setBusy(true);
    setJob(null);
    setRes(<Spinner>{t("tools.yt.starting")}</Spinner>);
    try {
      const { jobId } = await api.json<{ jobId: string }>("/api/tools/youtube", { method: "POST", body: { url: url.trim(), mode, quality } });
      const tick = async () => {
        try {
          const j = await api.json<YoutubeJob>(`/api/tools/youtube/${encodeURIComponent(jobId)}`);
          setJob({ ...j, id: jobId });
          setRes(j.status === "error" ? <Notice kind="error">{j.error || t("tools.yt.failed")}</Notice> : null);
          if (j.status === "done" || j.status === "error") { clearInterval(timer.current); setBusy(false); }
        } catch (err) { clearInterval(timer.current); setBusy(false); setRes(fail(err)); }
      };
      timer.current = setInterval(tick, 1000);
      void tick();
    } catch (err) { setRes(fail(err)); setBusy(false); }
  };
  const pct = Math.max(0, Math.min(100, Math.round(job?.progress || 0)));

  return (
    <section className="card">
      <h2>{t("tools.yt.title")}</h2>
      <p className="card-lead">{t("tools.yt.lead")}</p>
      <TextField label={t("tools.yt.url")} type="url" value={url} placeholder="https://www.youtube.com/watch?v=…" spellCheck={false} autoComplete="off" disabled={!ok}
        onChange={(e) => setUrl(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void run(); }} />
      <div className="row" style={{ alignItems: "end" }}>
        <Select label={t("tools.yt.mode")} value={mode} onChange={(e) => setMode(e.target.value)} disabled={!ok}>
          <option value="video">{t("tools.yt.video")}</option><option value="audio">{t("tools.yt.audio")}</option>
        </Select>
        <Select label={t("tools.yt.quality")} value={quality} onChange={(e) => setQuality(e.target.value)} disabled={!ok}>
          <option value="best">{t("tools.yt.best")}</option><option value="1080">1080p</option><option value="720">720p</option>
        </Select>
        <Button disabled={!ok || busy} onClick={run}>{t("tools.yt.go")}</Button>
      </div>
      <p className="caption">{t("tools.yt.rights")}{ok && !info?.ffmpeg ? ` ${t("tools.yt.noFfmpeg")}` : ""}</p>
      {failed && <Notice>{t("tools.na")}</Notice>}
      {info && !info.ytdlp && <Notice kind="warn">{t("tools.yt.noYtdlp")}</Notice>}
      {job && job.status !== "error" && (
        <div className="stack">
          <div className="row"><b>{job.title || job.filename || (job.status === "queued" ? t("tools.yt.queued") : t("tools.yt.loading"))}</b><span className="spacer" />
            <span className="caption">{job.status === "done" ? t("tools.yt.done") : `${pct} %${[job.speed, job.eta ? t("tools.yt.eta", { eta: job.eta }) : ""].filter(Boolean).map((x) => ` · ${x}`).join("")}`}</span></div>
          <Progress value={job.status === "done" ? 100 : pct} label={t("tools.yt.title")} />
          {job.status === "done" && <YoutubeDone id={job.id} name={job.filename || "video"} />}
        </div>
      )}
      {res}
    </section>
  );
}

function YoutubeDone({ id, name }: { id: string; name: string }) {
  const { t } = useTranslation();
  const api = useApi();
  const [msg, setMsg] = useState("");
  return (
    <div className="row">
      <Button icon="download" onClick={async () => {
        try { await saveResponse(await api.file(`/api/tools/youtube/${encodeURIComponent(id)}/file`), name); } catch (err) { setMsg(errText(err)); }
      }}>{t("tools.yt.download")}</Button>
      <Button icon="folder" onClick={async () => {
        try { await api.json(`/api/tools/youtube/${encodeURIComponent(id)}/reveal`, { method: "POST", body: {} }); setMsg(""); }
        catch (err) { setMsg(err instanceof ApiError && err.notAvailable ? t("tools.naShort") : errText(err)); }
      }}>{t("tools.yt.reveal")}</Button>
      {msg && <span className="caption">{msg}</span>}
    </div>
  );
}

type MissingFont = { name: string; replacement: string; slides: number[]; installable: boolean };

/** Lassen sich fehlende Schriften aus der Datei installieren, wird erst gefragt und dann genau einmal gespeichert. */
export function PptxTool() {
  const { t } = useTranslation();
  const api = useApi();
  const fail = useToolError();
  const [res, setRes] = useState<ReactNode>(null);
  const [busy, setBusy] = useState(false);

  const save = async (f: File, r: Response, missing: MissingFont[], installed: string[]) => {
    const report = decodeURIComponent(r.headers.get("X-Report") || "");
    const { name } = await saveResponse(r, f.name.replace(/\.pptx$/i, "") + "_propresenter.pptx");
    setRes(<>
      {installed.length > 0 && <Notice kind="ok">{t("tools.pptx.fontsInstalled", { names: installed.join(", ") })}</Notice>}
      {missing.length > 0 && <Notice kind="warn"><MissingFonts missing={missing} /><div>{t("tools.pptx.fontsHint")}</div></Notice>}
      <Notice kind="ok">{t("tools.done", { name })}</Notice>
      {report && <details open><summary>{t("tools.pptx.report")}</summary><pre className="report">{report}</pre></details>}
    </>);
  };
  const run = async (f: File, installed: string[] = []) => {
    setBusy(true);
    setRes(<Spinner>{t("tools.pptx.busy", { name: f.name })}</Spinner>);
    try {
      const fd = new FormData();
      fd.append("file", f);
      const r = await api.file("/api/pptx/propresenter", { method: "POST", form: fd });
      const missing = headerJson<MissingFont[]>(r, "X-Missing-Fonts", []);
      const inside = missing.filter((m) => m.installable).map((m) => m.name);
      if (inside.length > 0 && installed.length === 0) ask(f, r, missing, inside);
      else await save(f, r, missing, installed);
    } catch (err) { setRes(fail(err)); }
    setBusy(false);
  };
  const ask = (f: File, r: Response, missing: MissingFont[], inside: string[], problem: ReactNode = null) => {
    const skip = async () => {
      try { await save(f, r, missing, []); } catch (err) { setRes(fail(err)); }
    };
    setRes(<>
      {problem}
      <Notice kind="warn">
        <MissingFonts missing={missing} />
        <div>{t("tools.pptx.fontsFirst")}</div>
        {inside.length < missing.length && <div>{t("tools.pptx.fontsOnlySome", { names: inside.join(", ") })}</div>}
        <div className="row" style={{ marginTop: "var(--space-sm)" }}>
          <Button variant="primary" onClick={() => install(f, r, missing, inside)}>{t("tools.pptx.fontsInstall")}</Button>
          <Button variant="secondary" onClick={skip}>{t("tools.pptx.fontsSkip")}</Button>
        </div>
      </Notice>
    </>);
  };
  const install = async (f: File, r: Response, missing: MissingFont[], inside: string[]) => {
    setBusy(true);
    setRes(<Spinner>{t("tools.pptx.fontsInstalling")}</Spinner>);
    try {
      const fd = new FormData();
      fd.append("file", f);
      fd.append("fonts", JSON.stringify(inside));
      const done = await (await api.file("/api/fonts/install", { method: "POST", form: fd })).json() as { installed: string[] };
      await run(f, done.installed);
    } catch (err) { ask(f, r, missing, inside, fail(err)); }      // ohne Installation geht es trotzdem weiter
    setBusy(false);
  };
  return (
    <section className="card wide">
      <h2>{t("tools.pptx.title")}</h2>
      <p className="card-lead">{t("tools.pptx.lead")}</p>
      <Dropzone accept=".pptx" onFiles={(files) => run(files[0])} disabled={busy}><b>{t("tools.pptx.drop")}</b> {t("tools.pptx.dropHint")}</Dropzone>
      {res}
    </section>
  );
}

function MissingFonts({ missing }: { missing: MissingFont[] }) {
  const { t } = useTranslation();
  return (
    <>
      <b>{t("tools.pptx.fontsMissing", { count: missing.length })}</b>
      <ul>{missing.map((m) => <li key={m.name}>{t("tools.pptx.fontMissing", { name: m.name, replacement: m.replacement, slides: m.slides.join(", "), count: m.slides.length })}</li>)}</ul>
    </>
  );
}

function FontsTool() {
  const { t } = useTranslation();
  const api = useApi();
  const fail = useToolError();
  const fonts = useQuery({ queryKey: KEYS.fonts, queryFn: () => api.json<FontsResponse>("/api/fonts") });
  const [scan, setScan] = useState<FontScan | null>(null);
  const [res, setRes] = useState<ReactNode>(null);
  const [fileRes, setFileRes] = useState<ReactNode>(null);
  const [busy, setBusy] = useState(false);
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  useEffect(() => { if (fonts.data) setOverrides(fonts.data.settings.overrides || {}); }, [fonts.data]);
  const save = (body: object) => api.json<FontsResponse>("/api/fonts/settings", { method: "PUT", body });

  const doScan = async () => {
    setBusy(true);
    setRes(<Spinner>{t("tools.fonts.scanning")}</Spinner>);
    try { setScan(await api.json<FontScan>("/api/fonts/scan", { method: "POST", body: {} })); setRes(null); } catch (err) { setRes(fail(err)); }
    setBusy(false);
  };
  const fix = async () => {
    setBusy(true);
    setRes(<Spinner>{t("tools.fonts.fixing")}</Spinner>);
    try {
      const r = await api.json<FontFixResult>("/api/fonts/fix", { method: "POST", body: { fonts: null } });
      const reps = Array.isArray(r.replacements)
        ? (r.replacements as unknown[]).map((x) => (typeof x === "string" ? x : `${(x as { from?: string; name?: string }).from || (x as { name?: string }).name} → ${(x as { to?: string; replacement?: string }).to || (x as { replacement?: string }).replacement}`))
        : Object.entries((r.replacements || {}) as Record<string, string>).map(([a, b]) => `${a} → ${b}`);
      await doScan();
      setRes(<Notice kind="ok"><b>{t("tools.fonts.changed", { count: r.changed })}</b>
        {reps.length > 0 && <ul>{reps.map((x, i) => <li key={i}>{x}</li>)}</ul>}
        {r.backup && <div>{t("tools.fonts.backup")} <code>{r.backup}</code></div>}</Notice>);
    } catch (err) { setRes(fail(err)); }
    setBusy(false);
  };
  const repair = async (files: File[]) => {
    const f = files[0];
    setFileRes(<Spinner>{t("tools.fonts.repairing", { name: f.name })}</Spinner>);
    try {
      const fd = new FormData();
      fd.append("file", f);
      const r = await api.file("/api/fonts/convert", { method: "POST", form: fd });
      const list = headerJson<{ from: string; to: string; count?: number; reason?: string }[]>(r, "X-Font-Replacements", []);
      const { name } = await saveResponse(r, f.name);
      setFileRes(<Notice kind="ok">{t("tools.done", { name })}
        {list.length ? <ul>{list.map((x, i) => <li key={i}>{x.from} → {x.to}{x.count ? ` (${x.count}×)` : ""}{x.reason ? ` – ${x.reason}` : ""}</li>)}</ul> : <div>{t("tools.fonts.noneNeeded")}</div>}</Notice>);
    } catch (err) { setFileRes(fail(err)); }
  };

  const installed = [...(fonts.data?.installed ?? [])].sort(collator().compare);
  const rows = [...(scan?.fonts ?? [])].sort((a, b) => Number(a.installed) - Number(b.installed) || collator().compare(a.name, b.name));
  const missingN = rows.filter((f) => !f.installed).length;

  return (
    <section className="card wide">
      <h2>{t("tools.fonts.title")}</h2>
      <p className="card-lead">{t("tools.fonts.lead")}</p>
      {fonts.isError ? fail(fonts.error) : (
        <Switch checked={Boolean(fonts.data?.settings.auto_replace)} disabled={!fonts.data} label={t("tools.fonts.auto")}
          hint={fonts.data ? t("tools.fonts.installed", { count: fonts.data.installedCount }) : undefined}
          onChange={async (on) => { try { await save({ auto_replace: on }); await fonts.refetch(); } catch (err) { setRes(fail(err)); } }} />
      )}
      <div className="row">
        <Button disabled={busy || !fonts.data} onClick={doScan}>{t("tools.fonts.scan")}</Button>
        <ConfirmButton variant="danger" disabled={busy || !missingN} confirm={t("tools.fonts.fixConfirm")} onConfirm={fix}>{t("tools.fonts.fix")}</ConfirmButton>
      </div>
      {res}
      {scan && (rows.length ? (
        <>
          <div className="font-table-wrap">
            <table className="font-table">
              <thead><tr><th>{t("tools.fonts.font")}</th><th>{t("tools.fonts.status")}</th><th>{t("tools.fonts.replacement")}</th><th>{t("tools.fonts.used")}</th></tr></thead>
              <tbody>
                {rows.map((f) => {
                  const cur = overrides[f.name] || f.replacement || "";
                  const opts = (cur && !installed.includes(cur) ? [cur] : []).concat(installed);
                  return (
                    <tr key={f.name}>
                      <td>{f.name}</td>
                      <td>{f.installed ? <StatusBadge status="synced">{t("tools.fonts.isInstalled")}</StatusBadge> : <StatusBadge status="missing">{t("tools.fonts.missing")}</StatusBadge>}</td>
                      <td>{f.installed ? "–" : (
                        <div>
                          <Select aria-label={t("tools.fonts.replacementFor", { name: f.name })} value={cur} onChange={async (e) => {
                            const next = { ...overrides, [f.name]: e.target.value };
                            setOverrides(next);
                            try { await save({ overrides: next }); } catch (err) { setRes(fail(err)); }
                          }}>{opts.map((o) => <option key={o} value={o}>{o}</option>)}</Select>
                          <span className="font-prev" style={{ fontFamily: `'${cur}', sans-serif` }}>{t("tools.fonts.sample")}</span>
                          {f.reason && <div className="caption">{f.reason}</div>}
                        </div>
                      )}</td>
                      <td title={(f.docs || []).join(", ")}>{t("tools.fonts.presentations", { count: f.count })}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="caption">{scan.files != null ? `${t("tools.fonts.files", { count: scan.files })} ` : ""}{missingN ? t("tools.fonts.missingN", { count: missingN }) : t("tools.fonts.allInstalled")}</p>
        </>
      ) : <Notice>{t("tools.fonts.noneFound")}</Notice>)}
      <Dropzone accept=".pro,.pptx" onFiles={repair}><b>{t("tools.fonts.repairOne")}</b> {t("tools.fonts.repairHint")}</Dropzone>
      {fileRes}
    </section>
  );
}
