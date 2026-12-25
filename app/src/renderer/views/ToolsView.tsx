// Werkzeuge: Folien in Bilder, PowerPoint für ProPresenter, Video laden.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Button, TextField } from "../../design-system/components";
import { Dropzone, Notice, Progress, Select, Spinner } from "../../ui";
import { ApiError, headerJson, saveResponse } from "../api/client";
import { KEYS, useApi } from "../api/hooks";
import type { PptxCheck, ToolInfo, YoutubeJob } from "../api/types";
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
    const checkId = r.headers.get("X-Check-Id");
    const { name } = await saveResponse(r, f.name.replace(/\.pptx$/i, "") + "_propresenter.pptx");
    setRes(<>
      {installed.length > 0 && <Notice kind="ok">{t("tools.pptx.fontsInstalled", { names: installed.join(", ") })}</Notice>}
      {missing.length > 0 && <Notice kind="warn"><MissingFonts missing={missing} /><div>{t("tools.pptx.fontsHint")}</div></Notice>}
      <Notice kind="ok">{t("tools.done", { name })}</Notice>
      {checkId && <PptxDiff key={checkId} id={checkId} />}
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

/** Vorher/Nachher der Folien, die beim Vergleich mit dem Original auffallen (Fehler, sichtbar anders, stark verkleinert); auf Wunsch alle. */
function PptxDiff({ id }: { id: string }) {
  const { t } = useTranslation();
  const api = useApi();
  const fail = useToolError();
  const [data, setData] = useState<PptxCheck | null>(null);
  const [state, setState] = useState<ReactNode>(null);
  const [all, setAll] = useState(false);
  const load = async () => {
    setState(<Spinner>{t("tools.pptx.diffBusy")}</Spinner>);
    try {
      setData(await api.json<PptxCheck>(`/api/pptx/check/${encodeURIComponent(id)}`));
      setState(null);
    } catch (err) { setState(<>{fail(err)}<ShowButton onClick={load} /></>); }
  };
  if (!data) return <div className="stack">{state ?? <ShowButton onClick={load} />}</div>;

  const flagged = data.slides.filter((s) => s.flagged);
  const notes = data.slides.filter((s) => !s.flagged && s.findings.length > 0).length;
  return (
    <section className="stack" aria-label={t("tools.pptx.diffTitle")}>
      <div className="row">
        <b>{flagged.length ? t("tools.pptx.diffFlagged", { count: flagged.length, total: data.slides.length }) : t("tools.pptx.diffNone")}</b>
        <span className="spacer" />
        {flagged.length < data.slides.length && <Button variant="secondary" onClick={() => setAll(!all)}>{t(all ? "tools.pptx.diffOnly" : "tools.pptx.diffAll")}</Button>}
      </div>
      {notes > 0 && !all && <p className="caption">{t("tools.pptx.diffNotes", { count: notes })}</p>}
      {data.general.length > 0 && <Notice kind="error"><ul>{data.general.map((x) => <li key={x}>{x}</li>)}</ul></Notice>}
      {data.problem && <Notice kind="warn">{data.problem}</Notice>}
      {data.fontsBefore.length > 0 && <Notice kind="warn">{t("tools.pptx.diffFontsBefore", { names: data.fontsBefore.join(", "), count: data.fontsBefore.length })}</Notice>}
      {!data.engine && <Notice>{t("tools.pptx.diffNoEngine")}</Notice>}
      {data.engine === "libreoffice" && !data.problem && <p className="caption">{t("tools.pptx.diffLibreOffice")}</p>}
      {(all ? data.slides : flagged).map((s) => (
        <article key={s.slide} className="pptx-diff">
          <div className="row">
            <b>{t("tools.pptx.diffSlide", { slide: s.slide })}</b>
            <span className="caption">{[
              t(s.split ? "tools.pptx.diffStep" : "tools.pptx.diffOriginal", { original: s.original }),
              s.diff !== null && !s.split ? t("tools.pptx.diffValue", { value: s.diff }) : "",
            ].filter(Boolean).join(" · ")}</span>
          </div>
          {s.findings.length > 0 && <ul>{s.findings.map((f, i) => <li key={i} className={f.error ? "is-error" : undefined}>{f.text}</li>)}</ul>}
          {s.before && s.after && (
            <div className="pptx-diff-pair">
              <figure><figcaption>{t("tools.pptx.diffBefore")}</figcaption><img src={s.before} alt={`${t("tools.pptx.diffBefore")}, ${t("tools.pptx.diffOriginal", { original: s.original })}`} /></figure>
              <figure><figcaption>{t("tools.pptx.diffAfter")}</figcaption><img src={s.after} alt={`${t("tools.pptx.diffAfter")}, ${t("tools.pptx.diffSlide", { slide: s.slide })}`} /></figure>
            </div>
          )}
        </article>
      ))}
    </section>
  );
}

function ShowButton({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation();
  return <div><Button variant="secondary" onClick={onClick}>{t("tools.pptx.diffShow")}</Button></div>;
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
