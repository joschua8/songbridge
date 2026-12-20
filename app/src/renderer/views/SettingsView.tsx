// Einstellungen: ChurchTools-Anmeldung, Darstellung und Sprache, ProPresenter-Ordner, Makros, Updates, Liederdatenbank.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Button, TextField } from "../../design-system/components";
import { Checkbox, Notice, Segmented, Select, Switch, useToast } from "../../ui";
import { KEYS, useApi, useAppSettings, useCt, useLibrary, useSaveLibrary, useSetCt, useSongs } from "../api/hooks";
import type { AppSettings, CtStatus, MacroRule } from "../api/types";
import { useBridge, useUpdateStatus } from "../bridge";
import i18n, { fmtDateTime } from "../../i18n";
import { Page } from "../Shell";
import { useApp } from "../store";
import { errText } from "./common";

export function SettingsView() {
  const { t } = useTranslation();
  return (
    <Page title={t("settings.title")} lead={t("settings.lead")}>
      <div className="settings">
        <div className="settings-col">
          <AccountCard />
          <AppearanceCard />
          <UpdatesCard />
          <DatabaseCard />
        </div>
        <div className="settings-col">
          <FoldersCard />
          <MacrosCard />
        </div>
      </div>
    </Page>
  );
}

function usePutSettings() {
  const api = useApi();
  const qc = useQueryClient();
  return async (body: Partial<AppSettings> & { forgetToken?: boolean }) => {
    const res = await api.json<AppSettings>("/api/settings", { method: "PUT", body });
    qc.setQueryData(KEYS.settings, res);
    return res;
  };
}

// ------------------------------------------------------------------ ChurchTools

function AccountCard() {
  const { t } = useTranslation();
  const api = useApi();
  const app = useApp();
  const ct = useCt();
  const setCt = useSetCt();
  const settings = useAppSettings();
  const put = usePutSettings();
  const cfg = settings.data;
  const [form, setForm] = useState({ url: "", user: "", password: "", totp: "", token: "", remember: false, rememberPassword: true });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<ReactNode>(null);
  const [needsTotp, setNeedsTotp] = useState(false);
  useEffect(() => { if (cfg) setForm((f) => ({ ...f, url: f.url || cfg.ctUrl || cfg.defaultUrl, user: f.user || cfg.ctUser || "" })); }, [cfg]);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const login = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const s = await api.json<CtStatus>("/api/ct/login", { method: "POST", body: form });
      setCt(s);
      await settings.refetch();
      setForm((f) => ({ ...f, password: "", totp: "", token: "" }));
      setMsg(<Notice kind="ok" action={<><Button onClick={() => app.go("plan")}>{t("nav.plan")}</Button><Button onClick={() => app.go("import")}>{t("nav.sync")}</Button></>}>{t("settings.ct.success")}</Notice>);
    } catch (err) {
      setMsg(<Notice kind="error">{errText(err)}</Notice>);
      setNeedsTotp(Boolean((err as { data?: { needsTotp?: boolean } }).data?.needsTotp));
    }
    setBusy(false);
  };
  const saved = cfg?.ctTokenSaved || cfg?.ctPasswordSaved;
  const forget = async () => { try { await put({ forgetToken: true }); } catch (err) { setMsg(<Notice kind="error">{errText(err)}</Notice>); } };
  const enter = (e: React.KeyboardEvent) => { if (e.key === "Enter") void login(); };

  return (
    <section className="card">
      <h2>{t("settings.ct.title")}</h2>
      <p className="card-lead">{t("settings.ct.lead")}</p>
      {ct.loggedIn ? (
        <>
          <Notice kind="ok" action={<Button onClick={async () => { setCt(await api.json<CtStatus>("/api/ct/logout", { method: "POST", body: {} })); setMsg(null); }}>{t("settings.ct.logout")}</Button>}>
            <b>{t("settings.ct.loggedIn", { user: ct.user })}</b><div className="caption">{ct.url}</div>
          </Notice>
          {saved && <p className="caption">{cfg?.ctTokenSaved ? t("settings.ct.tokenSaved") : t("settings.ct.passwordSaved")} <button type="button" className="linkbtn" onClick={forget}>{t("settings.ct.forget")}</button></p>}
          {msg}
        </>
      ) : (
        <>
          {ct.autoError && <Notice kind="warn">{ct.autoError}</Notice>}
          <TextField label={t("settings.ct.url")} type="url" value={form.url} placeholder="https://deine-gemeinde.church.tools" onChange={set("url")} />
          <div className="grid2">
            <TextField label={t("settings.ct.user")} value={form.user} autoComplete="username" onChange={set("user")} onKeyDown={enter} />
            <TextField label={t("settings.ct.password")} type="password" value={form.password} autoComplete="current-password" onChange={set("password")} onKeyDown={enter} />
          </div>
          <TextField label={t("settings.ct.totp")} value={form.totp} inputMode="numeric" autoComplete="one-time-code" onChange={set("totp")} onKeyDown={enter} autoFocus={needsTotp} />
          <Checkbox checked={form.rememberPassword} onChange={(on) => setForm((f) => ({ ...f, rememberPassword: on }))} label={t("settings.ct.rememberPassword")} />
          <details>
            <summary className="sb-label">{t("settings.ct.withToken")}</summary>
            <div className="stack" style={{ marginTop: 8 }}>
              <TextField label={t("settings.ct.token")} type="password" value={form.token} onChange={set("token")} onKeyDown={enter} />
              <Checkbox checked={form.remember} onChange={(on) => setForm((f) => ({ ...f, remember: on }))} label={t("settings.ct.rememberToken")} />
            </div>
          </details>
          <div className="row">
            <Button variant="primary" disabled={busy} onClick={login}>{busy ? t("settings.ct.loggingIn") : t("settings.ct.login")}</Button>
            {saved && <Button variant="quiet" onClick={forget}>{t("settings.ct.forget")}</Button>}
          </div>
          {msg}
          <p className="caption">{t("settings.ct.privacy")}</p>
        </>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ Darstellung und Sprache

function AppearanceCard() {
  const { t } = useTranslation();
  const settings = useAppSettings();
  const put = usePutSettings();
  const bridge = useBridge();
  const toast = useToast();
  const cfg = settings.data;
  const change = async (body: Partial<AppSettings>) => {
    try {
      await put(body);
      if (body.language) { await i18n.changeLanguage(body.language); void bridge.app.setLanguage(body.language); }
    } catch (err) { toast("error", errText(err)); }
  };
  return (
    <section className="card">
      <h2>{t("settings.look.title")}</h2>
      <div className="stack">
        <span className="sb-label">{t("settings.look.theme")}</span>
        <Segmented label={t("settings.look.theme")} value={cfg?.theme ?? "dark"} onChange={(v) => change({ theme: v })}
          items={[{ id: "system", label: t("settings.look.system") }, { id: "dark", label: t("settings.look.dark") }, { id: "light", label: t("settings.look.light") }]} />
      </div>
      <div className="stack">
        <span className="sb-label">{t("settings.look.language")}</span>
        <Segmented label={t("settings.look.language")} value={(cfg?.language || i18n.language) as "de" | "en"} onChange={(v) => change({ language: v })}
          items={[{ id: "de", label: "Deutsch" }, { id: "en", label: "English" }]} />
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ ProPresenter-Ordner

function PathField({ label, value, placeholder, info, onSave }: { label: string; value: string; placeholder: string; info?: ReactNode; onSave: (v: string) => Promise<unknown> }) {
  const { t } = useTranslation();
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  const save = () => void onSave(v.trim());
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div className="path-row">
        <TextField label={label} value={v} placeholder={placeholder} spellCheck={false} onChange={(e) => setV(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
        <Button onClick={save}>{t("settings.apply")}</Button>
      </div>
      {info && <div className="caption">{info}</div>}
    </div>
  );
}

function useLibrarySaver() {
  const app = useApp();
  const save = useSaveLibrary((rematch) => { app.bumpSync(); if (rematch) app.bumpPlan(); });
  const [msg, setMsg] = useState<ReactNode>(null);
  const run = async (patch: Parameters<typeof save>[0], rematch: boolean, ok?: string) => {
    setMsg(null);
    try { await save(patch, rematch); if (ok) setMsg(<Notice kind="ok">{ok}</Notice>); return true; }
    catch (err) { setMsg(<Notice kind="error">{errText(err)}</Notice>); return false; }
  };
  return { run, msg, setMsg };
}

function FoldersCard() {
  const { t } = useTranslation();
  const lib = useLibrary();
  const { run, msg } = useLibrarySaver();
  const d = lib.data;
  if (!d) return <section className="card"><h2>ProPresenter</h2>{lib.isError ? <Notice kind="error">{errText(lib.error)}</Notice> : <p className="subtle">{t("common.loading")}</p>}</section>;
  const s = d.settings;
  const libs = d.libraries;
  const move = (i: number, j: number) => { const order = [...libs]; [order[i], order[j]] = [order[j], order[i]]; void run({ library_order: order }, true); };
  return (
    <section className="card">
      <h2>ProPresenter</h2>
      <p className="card-lead">{t("settings.pp.lead")}</p>
      <PathField label={t("settings.pp.songLib")} value={s.song_library} placeholder={d.songDir && !s.song_library ? t("settings.auto", { path: d.songDir }) : t("settings.pp.enterPath")}
        info={d.songDirOk ? t("settings.pp.songLibOk", { dir: d.songDir, count: d.songDirCount }) : <span style={{ color: "var(--danger)" }}>{t("settings.pp.songLibMissing")}</span>}
        onSave={(v) => run({ song_library: v }, true, t("common.saved"))} />
      {d.libraryDirs.length > 0 && (
        <Select label={t("settings.pp.found")} value={d.libraryDirs.some((x) => x.path === d.songDir) ? d.songDir : ""} onChange={(e) => e.target.value && void run({ song_library: e.target.value }, true, t("common.saved"))}>
          <option value="">{t("settings.pp.pickLibrary")}</option>
          {d.libraryDirs.map((x) => <option key={x.path} value={x.path}>{x.name}</option>)}
        </Select>
      )}
      <details>
        <summary className="sb-label">{t("settings.pp.workFolder")}</summary>
        <div style={{ marginTop: 8 }}>
          <PathField label={t("settings.pp.workFolderLabel")} value={s.show_root} placeholder={d.detected ? t("settings.auto", { path: d.detected }) : t("settings.pp.notFound")}
            info={d.root ? t("settings.pp.workFolderInfo", { root: d.root, docs: d.docs.length, libs: d.libraries.length }) : t("settings.pp.noWorkFolder")}
            onSave={(v) => run({ show_root: v }, true)} />
        </div>
      </details>
      <PathField label={t("settings.pp.silence")} value={s.silence_dir} placeholder={t("settings.pp.silencePh")}
        info={!s.silence_dir ? t("settings.pp.silenceHint") : d.silenceCount ? t("settings.pp.silenceOk", { count: d.silenceCount }) : <span style={{ color: "var(--danger)" }}>{t("settings.pp.silenceNone")}</span>}
        onSave={(v) => run({ silence_dir: v }, true, t("common.saved"))} />
      <div className="stack" style={{ gap: 4 }}>
        <span className="sb-label">{t("settings.pp.order")}</span>
        <span className="caption">{t("settings.pp.orderHint")}</span>
        <ol className="lib-order">
          {libs.map((l, i) => (
            <li key={l}><span className="caption">{i + 1}.</span><span>{l}</span>
              <Button variant="quiet" icon="arrowUp" aria-label={t("settings.pp.up")} title={t("settings.pp.up")} disabled={!i} onClick={() => move(i, i - 1)} />
              <Button variant="quiet" icon="arrowDown" aria-label={t("settings.pp.down")} title={t("settings.pp.down")} disabled={i === libs.length - 1} onClick={() => move(i, i + 1)} /></li>
          ))}
        </ol>
      </div>
      {msg}
    </section>
  );
}

// ------------------------------------------------------------------ Makros

const MODES: MacroRule["mode"][] = ["header", "slide-before", "slide-after"];

function MacrosCard() {
  const { t } = useTranslation();
  const lib = useLibrary();
  const { run, msg, setMsg } = useLibrarySaver();
  const d = lib.data;
  const [rules, setRules] = useState<MacroRule[]>([]);
  useEffect(() => { if (d) setRules(d.settings.macro_rules || []); }, [d]);
  if (!d) return null;
  const s = d.settings, macros = d.macros || [];
  // Gespeicherte Regel über die Kennung, sonst über den Namen finden (ProPresenter vergab bei der Umstellung auf die
  // Datenbank neue Kennungen).
  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
  const hit = (r: MacroRule) => macros.find((m) => m.uuid.toUpperCase() === r.uuid.toUpperCase()) || macros.find((m) => same(m.name, r.name || ""));
  const setRule = (i: number, patch: Partial<MacroRule>) => setRules(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <section className="card">
      <h2>{t("settings.macros.title")}</h2>
      <p className="card-lead">{t("settings.macros.lead")}</p>
      <Checkbox checked={s.macros_enabled !== false} onChange={(on) => run({ macros_enabled: on }, false)} label={<>{t("settings.macros.enabled")} <span className="subtle">{t("settings.macros.enabledHint")}</span></>} />
      <PathField label={t("settings.macros.ppApi")} value={s.pp_api} placeholder={t("settings.macros.ppApiPh")} info={t("settings.macros.ppApiHint")} onSave={(v) => run({ pp_api: v }, false)} />
      <PathField label={t("settings.macros.file")} value={s.macros_file} placeholder={d.macrosFile && !s.macros_file && !s.pp_api ? t("settings.auto", { path: d.macrosFile }) : t("settings.automatic")}
        info={macros.length ? t("settings.macros.found", { count: macros.length, file: d.macrosFile, names: macros.slice(0, 8).map((m) => m.name).join(", ") + (macros.length > 8 ? " …" : "") })
          : <span style={{ color: "var(--danger)" }}>{d.macrosError || t("settings.macros.none")}</span>}
        onSave={(v) => run({ macros_file: v }, false)} />
      <div className="stack">
        <span className="sb-label">{t("settings.macros.rules")}</span>
        <span className="caption">{t("settings.macros.rulesHint")}</span>
        {rules.length ? rules.map((r, i) => {
          const found = hit(r);
          return (
            <div key={i} className="mrule">
              <input className="sb-input" value={r.match} placeholder={t("settings.macros.matchPh")} aria-label={t("settings.macros.match")} onChange={(e) => setRule(i, { match: e.target.value })} />
              <Select aria-label={t("settings.macros.macro")} value={(found || r).uuid} onChange={(e) => { const m = macros.find((x) => x.uuid === e.target.value); setRule(i, { uuid: e.target.value, name: m?.name ?? r.name }); }}>
                {!found && <option value={r.uuid}>{t("settings.macros.notFound", { name: r.name })}</option>}
                {macros.map((m) => <option key={m.uuid} value={m.uuid}>{m.name}</option>)}
              </Select>
              <Select aria-label={t("settings.macros.mode")} value={r.mode} onChange={(e) => setRule(i, { mode: e.target.value as MacroRule["mode"] })}>
                {MODES.map((m) => <option key={m} value={m}>{t(`settings.macros.m.${m}`)}</option>)}
              </Select>
              <Button variant="quiet" icon="close" aria-label={t("settings.macros.remove")} title={t("settings.macros.remove")} onClick={() => setRules(rules.filter((_, j) => j !== i))} />
            </div>
          );
        }) : <p className="caption">{t("settings.macros.noRules")}</p>}
        <div className="row">
          <Button icon="plus" onClick={() => {
            if (!macros.length) { setMsg(<Notice kind="warn">{t("settings.macros.needSource")}</Notice>); return; }
            setRules([...rules, { match: "", uuid: macros[0].uuid, name: macros[0].name, mode: "header" }]);
          }}>{t("settings.macros.add")}</Button>
          <Button onClick={() => run({ macro_rules: rules.filter((r) => r.match.trim() && r.uuid).map((r) => ({ ...r, match: r.match.trim() })) }, true, t("settings.macros.saved"))}>{t("settings.macros.save")}</Button>
        </div>
      </div>
      {msg}
    </section>
  );
}

// ------------------------------------------------------------------ Updates

function UpdatesCard() {
  const { t } = useTranslation();
  const bridge = useBridge();
  const u = useUpdateStatus();
  const settings = useAppSettings();
  const put = usePutSettings();
  if (!u) return null;
  const state = t(`update.state.${u.state}`) + (u.state === "downloading" && u.progress ? ` ${u.progress} %` : "");
  return (
    <section className="card">
      <h2>{t("settings.updates.title")}</h2>
      <p className="card-lead">{t("settings.updates.lead")}</p>
      <div className="kv">
        <span>{t("settings.updates.installed")}</span><span>{u.current}</span>
        <span>{t("settings.updates.status")}</span><span>{state}{u.version && u.state !== "idle" ? ` (${u.version})` : ""}</span>
        <span>{t("settings.updates.checked")}</span><span>{u.checkedAt ? fmtDateTime(u.checkedAt) : t("settings.updates.never")}</span>
      </div>
      <Switch checked={settings.data?.autoUpdate ?? true} disabled={u.state === "disabled"} label={t("settings.updates.auto")}
        onChange={async (on) => { await put({ autoUpdate: on }); await bridge.update.setAuto(on); }} />
      <div className="row"><Button icon="refresh" disabled={u.state === "disabled" || u.state === "checking" || u.state === "downloading"} onClick={() => void bridge.update.check()}>{t("settings.updates.check")}</Button></div>
      {u.state === "disabled" && u.reason && <Notice kind="warn">{t(`update.reason.${u.reason}`)}</Notice>}
      {u.state === "error" && <Notice kind="warn">{u.error}</Notice>}
      {u.state === "manual" && <Notice kind="ok" action={<a className="sb-btn sb-btn-secondary" href={u.manualUrl} target="_blank" rel="noopener noreferrer">{t("settings.updates.download")}</a>}>{t("settings.updates.manual", { version: u.version })}</Notice>}
      {u.state === "ready" && <Notice kind="ok" action={<Button variant="primary" onClick={() => void bridge.update.restartNow()}>{t("update.restart")}</Button>}>{t("update.ready", { version: u.version })}</Notice>}
    </section>
  );
}

// ------------------------------------------------------------------ Liederdatenbank

function DatabaseCard() {
  const { t } = useTranslation();
  const settings = useAppSettings();
  const { songs, missing } = useSongs();
  return (
    <section className="card">
      <h2>{t("settings.db.title")}</h2>
      <p className="card-lead">{t("settings.db.lead")}</p>
      <div className="kv">
        <span>{t("settings.db.folder")}</span><code>{settings.data?.songsDir}</code>
        <span>{t("settings.db.songs")}</span><span>{t("settings.db.songsN", { count: songs.length, manual: songs.filter((s) => s.manual).length })}</span>
        <span>{t("settings.db.noSng")}</span><span>{t("settings.db.noSngN", { count: missing.filter((m) => !m.covered).length })}</span>
      </div>
    </section>
  );
}

