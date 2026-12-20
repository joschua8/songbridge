// Neues Lied: Dateien hochladen (SongSelect, SongBeamer) oder Liedtext als Freitext eingeben; auch „Lied bearbeiten“.
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Button, StatusBadge, Tabs, TextField } from "../../design-system/components";
import { Checkbox, Dropzone, Notice } from "../../ui";
import { ApiError, songPath } from "../api/client";
import { KEYS, useApi } from "../api/hooks";
import type { FreetextInput, FreetextPreview, SongDetail, UploadResult } from "../api/types";
import { Page } from "../Shell";
import { store, useApp } from "../store";
import { errText, Sections, SongBadge } from "./common";

export function NewSongView() {
  const { t } = useTranslation();
  const app = useApp();
  const editing = app.view === "freetext" && app.editing;
  return (
    <Page title={editing ? t("newSong.editTitle") : t("newSong.title")} lead={editing ? t("newSong.editLead") : t("newSong.lead")}
      tabs={!editing && (
        <Tabs<"upload" | "freetext"> label={t("newSong.kind")} value={app.view === "freetext" ? "freetext" : "upload"} onChange={app.go}
          items={[{ id: "upload", label: t("newSong.upload") }, { id: "freetext", label: t("newSong.freetext") }]} />
      )}>
      <div hidden={app.view !== "upload"}><Upload /></div>
      <div hidden={app.view !== "freetext"}><Freetext /></div>
    </Page>
  );
}

// ------------------------------------------------------------------ Hochladen

function Upload() {
  const { t } = useTranslation();
  const api = useApi();
  const qc = useQueryClient();
  const app = useApp();
  const files = useRef(new Map<string, File>());
  const [results, setResults] = useState<Map<string, UploadResult>>(new Map());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const post = async (list: File[], mode: "ask" | "overwrite" | "copy") => {
    const fd = new FormData();
    list.forEach((f) => fd.append("files", f));
    fd.append("mode", mode);
    const data = await api.json<{ results: UploadResult[] }>("/api/songs/upload", { method: "POST", form: fd });
    setResults((old) => {
      const next = new Map(old);
      data.results.forEach((r) => next.set(r.file, r));
      return next;
    });
    if (data.results.some((r) => r.ok)) {
      await qc.invalidateQueries({ queryKey: KEYS.songs });
      app.bumpSync();
    }
  };

  const upload = async (list: File[]) => {
    files.current = new Map(list.map((f) => [f.name, f]));
    setResults(new Map());
    setError("");
    setBusy(true);
    try { await post(list, "ask"); } catch (err) { setError(errText(err)); }
    setBusy(false);
  };

  const resolve = async (names: string[], how: "overwrite" | "copy" | "skip") => {
    if (how === "skip") {
      setResults((old) => {
        const next = new Map(old);
        names.forEach((n) => next.set(n, { file: n, skipped: true }));
        return next;
      });
      return;
    }
    setBusy(true);
    try { await post(names.map((n) => files.current.get(n)).filter((f): f is File => Boolean(f)), how); }
    catch (err) { setResults((old) => new Map([...old, ...names.map((n) => [n, { file: n, error: errText(err) }] as const)])); }
    setBusy(false);
  };

  const rows = [...results.values()];
  const conflicts = rows.filter((r) => r.conflict).map((r) => r.file);
  const choice = (names: string[], all = false) => (
    <div className="row">
      <Button disabled={busy} onClick={() => resolve(names, "overwrite")}>{all ? t("upload.allReplace") : t("upload.replace")}</Button>
      <Button disabled={busy} onClick={() => resolve(names, "copy")}>{all ? t("upload.allCopy") : t("upload.copy")}</Button>
      <Button variant="quiet" disabled={busy} onClick={() => resolve(names, "skip")}>{all ? t("upload.allSkip") : t("upload.skip")}</Button>
    </div>
  );
  const warn = (r: UploadResult) => (r.warnings ?? []).map((w, i) => <div key={i} className="caption">{w}</div>);

  return (
    <div className="card" style={{ maxWidth: 760 }}>
      <h2>{t("upload.title")}</h2>
      <p className="card-lead"><Trans i18nKey="upload.lead" components={{ b: <b />, code: <code /> }} /></p>
      <Dropzone accept=".usr,.txt,.sng" multiple onFiles={upload} disabled={busy}>
        <b>{t("upload.drop")}</b> {t("upload.dropOr")}
      </Dropzone>
      {busy && !rows.length && <p className="subtle">{t("upload.busy")}</p>}
      {error && <Notice kind="error">{error}</Notice>}
      {rows.length > 0 && (
        <ul className="results">
          {rows.map((r) => (
            <li key={r.file}>
              {r.ok ? (
                <div className="row"><StatusBadge status="synced">{t("upload.saved")}</StatusBadge>
                  <button type="button" className="linkbtn" onClick={() => r.id && app.showSong(r.id)}>{r.title}</button>
                  <span className="subtle">({r.file})</span></div>
              ) : r.skipped ? (
                <div className="row subtle">{t("upload.skipped", { file: r.file })}</div>
              ) : r.conflict ? (
                <>
                  <div className="row"><StatusBadge status="changed" icon="alert">{t("upload.exists")}</StatusBadge>{r.file}: {r.error}
                    <button type="button" className="linkbtn" onClick={() => r.existingId && app.showSong(r.existingId)}>{t("upload.viewExisting")}</button></div>
                  {choice([r.file])}
                </>
              ) : (
                <div className="row"><StatusBadge status="missing">{t("common.error")}</StatusBadge>{r.file}: {r.error}</div>
              )}
              {warn(r)}
            </li>
          ))}
          {conflicts.length > 1 && <li><span className="subtle">{t("upload.conflicts", { count: conflicts.length })}</span>{choice(conflicts, true)}</li>}
        </ul>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ Freitext

const EMPTY: FreetextInput = { title: "", author: "", copyright: "", ccli: "", text: "", bilingual: false, bilingualTouched: false };

function Freetext() {
  const { t } = useTranslation();
  const api = useApi();
  const qc = useQueryClient();
  const app = useApp();
  const [form, setForm] = useState<FreetextInput>(() => ({ ...EMPTY, ...store.json<Partial<FreetextInput>>("freetext", {}) }));
  const [biAuto, setBiAuto] = useState(() => Boolean(form.bilingual && !form.bilingualTouched));
  const [song, setSong] = useState<SongDetail | null>(null);
  const [preview, setPreview] = useState<FreetextPreview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [info, setInfo] = useState<ReactNode>(null);
  const [saving, setSaving] = useState(false);
  const textRef = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  const editing = app.editing;

  // Entwurf eines neuen Liedes bleibt erhalten (auch nach Neustart).
  useEffect(() => { if (!editing) store.set("freetext", JSON.stringify(form)); }, [form, editing]);

  // „Bearbeiten“ aus der Bibliothek: Lied laden.
  useEffect(() => {
    if (!editing) { setSong(null); return; }
    let live = true;
    void api.json<SongDetail>(`/api/songs/${songPath(editing)}`).then((s) => {
      if (!live) return;
      setSong(s);
      setForm({ title: s.title, author: s.author, copyright: s.copyright, ccli: s.ccli, text: s.freetext, bilingual: s.langCount > 1, bilingualTouched: true });
      setBiAuto(false);
      setInfo(null);
      textRef.current?.focus();
    }).catch((err) => setInfo(<Notice kind="error">{errText(err)}</Notice>));
    return () => { live = false; };
  }, [editing, api]);

  // „Als Freitext erfassen“ aus der Bibliothek: Titel/Autor übernehmen, angefangener Text bleibt.
  useEffect(() => {
    if (!app.prefill) return;
    setForm((f) => ({ ...(editing ? EMPTY : f), title: app.prefill?.title ?? "", author: app.prefill?.author ?? "" }));
    textRef.current?.focus();
  }, [app.prefill?.n]);

  const endEdit = useCallback(() => {
    app.endEdit();
    setForm({ ...EMPTY, ...store.json<Partial<FreetextInput>>("freetext", {}) });
  }, [app]);

  // Live-Vorschau (250 ms nach der letzten Eingabe) und Vorschlag „Zweisprachig“.
  useEffect(() => {
    if (!form.text.trim()) { setPreview(null); setPreviewError(""); return; }
    const timer = setTimeout(async () => {
      try {
        const data = await api.json<FreetextPreview>("/api/songs/freetext/preview", { method: "POST", body: form });
        if (!form.bilingualTouched && data.detected) {
          if (data.detected.bilingual && !form.bilingual) { setBiAuto(true); setForm((f) => ({ ...f, bilingual: true })); return; }
          if (!data.detected.bilingual && form.bilingual && biAuto) { setBiAuto(false); setForm((f) => ({ ...f, bilingual: false })); return; }
        }
        setPreview(data);
        setPreviewError("");
      } catch (err) { setPreviewError(errText(err)); }
    }, 250);
    return () => clearTimeout(timer);
  }, [form, biAuto, api]);

  const set = (k: keyof FreetextInput) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const saveNew = async (mode: "ask" | "overwrite" | "copy") => {
    try {
      const res = await api.json<{ id: string; title: string; warnings: string[] }>("/api/songs/freetext", { method: "POST", body: { ...form, mode } });
      setForm(EMPTY);
      setBiAuto(false);
      await qc.invalidateQueries({ queryKey: KEYS.songs });
      app.bumpSync();
      setInfo(
        <Notice kind="ok">
          <div className="row">{t("freetext.saved")} <button type="button" className="linkbtn" onClick={() => app.showSong(res.id)}>{res.title}</button></div>
          {mode !== "ask" && res.warnings[0] && <div className="caption">{res.warnings[0]}</div>}
        </Notice>,
      );
    } catch (err) {
      if (!(err instanceof ApiError && err.data.conflict)) throw err;
      setInfo(
        <Notice kind="warn" action={<>
          <Button onClick={() => void guard(() => saveNew("overwrite"))}>{t("freetext.replace")}</Button>
          <Button onClick={() => void guard(() => saveNew("copy"))}>{t("freetext.copy")}</Button></>}>
          {err.message} <button type="button" className="linkbtn" onClick={() => err.data.existingId && app.showSong(err.data.existingId)}>{t("freetext.view")}</button>
        </Notice>,
      );
    }
  };

  const guard = async (what: () => Promise<void>) => {
    setSaving(true);
    try { await what(); } catch (err) { setInfo(<Notice kind="error">{errText(err)}</Notice>); }
    setSaving(false);
  };

  const save = () => guard(async () => {
    setInfo(null);
    if (!editing) return saveNew("ask");
    const res = await api.json<{ id: string }>(`/api/songs/${songPath(editing)}`, { method: "PUT", body: form });
    endEdit();
    await qc.invalidateQueries({ queryKey: KEYS.songs });
    app.bumpSync();
    app.showSong(res.id);
  });

  const notes: string[] = [];
  if (song && !song.manual) notes.push(t("freetext.ctNote"));
  if (song && song.langCount > 1) notes.push(t("freetext.biNote"));
  const biHint = form.bilingual
    ? biAuto ? t("freetext.biAuto", { reason: preview?.detected?.reason ?? "" }) : t("freetext.biManual")
    : preview?.detected?.bilingual ? t("freetext.biSuggest", { reason: preview.detected.reason }) : "";
  const seen = new Set<string>();

  return (
    <div className="two-col">
      <div className="card">
        <h2>{song ? <>{t("freetext.editHead", { title: song.title })} <SongBadge song={song} /></> : t("freetext.head")}</h2>
        {!song && <p className="card-lead">{t("freetext.lead")}</p>}
        {notes.map((n, i) => <Notice key={i}>{n}</Notice>)}
        <div className="grid2">
          <TextField label={t("freetext.titleLabel")} value={form.title} onChange={set("title")} autoComplete="off" />
          <TextField label={t("freetext.author")} value={form.author} onChange={set("author")} autoComplete="off" />
          <TextField label={t("freetext.copyright")} value={form.copyright} onChange={set("copyright")} placeholder={t("freetext.copyrightPh")} autoComplete="off" />
          <TextField label={t("freetext.ccli")} value={form.ccli} onChange={set("ccli")} inputMode="numeric" autoComplete="off" />
        </div>
        <details className="help" open={!song}>
          <summary>{t("freetext.helpTitle")}</summary>
          <ul>{(t("freetext.helpItems", { returnObjects: true }) as string[]).map((x, i) => <li key={i}><Trans defaults={x} components={{ b: <b />, code: <code /> }} /></li>)}</ul>
          <pre>{t("freetext.helpExample")}</pre>
        </details>
        <div className="lyrics-input">
          <TextField multiline mono label={t("freetext.lyrics")} value={form.text} spellCheck={false}
            onChange={set("text")} inputRef={textRef} />
        </div>
        <div className="stack">
          <Checkbox checked={form.bilingual} label={t("freetext.bilingual")}
            onChange={(on) => { setBiAuto(false); setForm((f) => ({ ...f, bilingual: on, bilingualTouched: true })); }} />
          {biHint && <span className="caption">{biHint}</span>}
        </div>
        <div className="row">
          <Button variant="primary" disabled={saving} onClick={save}>{song ? t("freetext.saveChanges") : t("freetext.save")}</Button>
          {song
            ? <Button onClick={() => { const id = editing!; endEdit(); app.showSong(id); }}>{t("common.cancel")}</Button>
            : <Button variant="quiet" onClick={() => { setForm(EMPTY); setBiAuto(false); setInfo(null); }}>{t("freetext.clear")}</Button>}
          {saving && <span className="subtle">{t("common.saving")}</span>}
        </div>
        {info}
      </div>
      <div className="card">
        <h2>{t("freetext.previewHead")}</h2>
        {preview?.warnings.map((w, i) => <Notice key={i} kind="warn">{w}</Notice>)}
        {previewError && <Notice kind="error">{previewError}</Notice>}
        {preview?.sections.length ? (
          <>
            <div className="order"><span className="caption">{t("freetext.order")}</span>
              {preview.sections.map((s, i) => <span key={i} className="sb-tag">{s.label}</span>)}</div>
            <Sections langCount={preview.langCount || 1} emptyLine={t("freetext.emptySection")}
              sections={preview.sections.filter((s) => !seen.has(s.label) && seen.add(s.label))} />
          </>
        ) : !previewError && <p className="subtle">{t("freetext.noText")}</p>}
      </div>
    </div>
  );
}
