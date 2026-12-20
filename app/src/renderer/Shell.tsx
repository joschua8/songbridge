// Rahmen der App: Seitenleiste, Ansichten, ConnectionBar, Update-Hinweis, Sprache und Darstellung.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Button, ConnectionBar, Icon, Sidebar } from "../design-system/components";
import { useApi, useAppSettings, useCt, useLibrary } from "./api/hooks";
import { useBridge, useUpdateStatus } from "./bridge";
import i18n, { languageFromLocale } from "../i18n";
import { AppStateProvider, NAV, navOf, useApp, type NavId } from "./store";
import { ExportView } from "./views/ExportView";
import { LibraryView } from "./views/LibraryView";
import { NewSongView } from "./views/NewSongView";
import { PlanView } from "./views/PlanView";
import { SettingsView } from "./views/SettingsView";
import { SyncView } from "./views/SyncView";
import { ToolsView } from "./views/ToolsView";

export function Shell() {
  return (
    <AppStateProvider initial="songs">
      <Preferences />
      <Frame />
    </AppStateProvider>
  );
}

/** Sprache und Darstellung aus /api/settings anwenden; beim ersten Start die Systemsprache speichern. */
function Preferences() {
  const api = useApi();
  const bridge = useBridge();
  const settings = useAppSettings();
  const theme = settings.data?.theme ?? "dark";
  const language = settings.data?.language;
  const loaded = Boolean(settings.data);
  const refetch = settings.refetch;

  useEffect(() => {
    if (!loaded) return;
    if (language === "de" || language === "en") {
      if (i18n.language !== language) void i18n.changeLanguage(language);
      void bridge.app.setLanguage(language);
      return;
    }
    // Erster Start: Systemsprache übernehmen und merken.
    void bridge.app.locale().then((loc) => {
      const lang = languageFromLocale(loc);
      void i18n.changeLanguage(lang);
      void bridge.app.setLanguage(lang);
      void api.json("/api/settings", { method: "PUT", body: { language: lang } }).then(() => refetch());
    });
  }, [language, loaded, api, bridge, refetch]);

  useEffect(() => {
    const root = document.documentElement;
    if (theme !== "system") {
      root.dataset.theme = theme;
      return;
    }
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const apply = () => (root.dataset.theme = mq.matches ? "light" : "dark");
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [theme]);

  useEffect(() => {
    document.documentElement.lang = i18n.language;
  }, [language]);
  return null;
}

const VIEWS: Record<NavId, () => ReactNode> = {
  plan: () => <PlanView />,
  songs: () => <LibraryView />,
  new: () => <NewSongView />,
  export: () => <ExportView />,
  sync: () => <SyncView />,
  tools: () => <ToolsView />,
  settings: () => <SettingsView />,
};

function Frame() {
  const { t } = useTranslation();
  const app = useApp();
  const bridge = useBridge();
  const ct = useCt();
  const update = useUpdateStatus();
  const started = useRef(false);

  // Ohne gespeicherte Ansicht: angemeldet -> Ablaufplan, sonst Bibliothek (wie bisher).
  useEffect(() => {
    if (started.current || !ct.loggedIn) return;
    started.current = true;
    if (!localStorage.getItem("tab")) app.go("plan");
  }, [ct.loggedIn, app]);
  useEffect(() => bridge.app.onOpenSettings(() => app.go("settings")), [bridge, app]);

  const activeNav: NavId = app.view === "freetext" && app.editing ? "songs" : navOf(app.view);
  const syncTodo = Object.values(app.pipe).reduce((n, p) => n + (p?.todo ?? 0), 0);
  const updatePending = update?.state === "ready" || update?.state === "waiting";
  const items = NAV.map((n) => ({
    id: n.id, icon: n.icon, label: t(`nav.${n.id}`), group: n.group === "foot" ? "foot" : t(`nav.group.${n.group}`),
    extra: n.id === "sync" && syncTodo > 0 ? <span className="nav-count" title={t("nav.syncOpen", { count: syncTodo })}>{syncTodo}</span>
      : n.id === "settings" && updatePending ? <span className="nav-dot" role="img" aria-label={t("update.title")} /> : undefined,
  }));

  return (
    <div className="app sb-root">
      <Sidebar label={t("nav.label")} items={items} value={activeNav} onChange={(id) => app.openNav(id as NavId)}
        status={<SideStatus />}
        footer={update ? <span className="version">{t("nav.version", { version: update.current })}</span> : null} />
      <main className="content">
        {NAV.map((n) => (app.visited.has(n.id) || activeNav === n.id) && (
          <div key={n.id} className="view" hidden={activeNav !== n.id}>{VIEWS[n.id]()}</div>
        ))}
      </main>
      <UpdateToast />
    </div>
  );
}

/** Anmeldestatus unten in der Seitenleiste: ChurchTools und ProPresenter, jeweils Symbol und Wort. Klick -> Einstellungen. */
function SideStatus() {
  const { t } = useTranslation();
  const app = useApp();
  const ct = useCt();
  const lib = useLibrary();
  const ppOk = Boolean(lib.data?.songDirOk);
  const row = (name: string, ok: boolean, detail: string) => (
    <button type="button" className={ok ? "side-status is-ok" : "side-status"} title={`${name}: ${detail}`} onClick={() => app.go("settings")}>
      <Icon name={ok ? "check" : "alert"} size={14} />
      <span className="side-status-text"><b>{name}</b><span>{detail}</span></span>
    </button>
  );
  return (
    <div className="side-status-list" aria-label={t("conn.label")}>
      {row("ChurchTools", ct.loggedIn, ct.loggedIn ? ct.user || t("conn.loggedIn") : t("conn.notLoggedIn"))}
      {row("ProPresenter", ppOk, !lib.data ? t("conn.checking") : ppOk ? t("conn.library", { count: lib.data.songDirCount }) : t("conn.noLibrary"))}
    </div>
  );
}

/** Seitenkopf einer Ansicht: Titel, Kurzbeschreibung, Aktionen; darunter ConnectionBar und Tabs. */
export function Page({ title, lead, actions, connection, tabs, children, fill }: {
  title: ReactNode; lead?: ReactNode; actions?: ReactNode; connection?: boolean; tabs?: ReactNode; children: ReactNode; fill?: boolean;
}) {
  return (
    <section className={fill ? "page is-fill" : "page"}>
      <header className="page-head">
        <div className="page-title"><h1>{title}</h1>{lead && <p>{lead}</p>}</div>
        {actions && <div className="row">{actions}</div>}
      </header>
      {connection && <Connection />}
      {tabs && <div className="page-tabs">{tabs}</div>}
      {children}
    </section>
  );
}

/** ChurchTools ━━ Logo ━━ ProPresenter. Ein Klick führt zu den Einstellungen. */
export function Connection() {
  const { t } = useTranslation();
  const app = useApp();
  const ct = useCt();
  const lib = useLibrary();
  const ppOk = Boolean(lib.data?.songDirOk);
  return (
    <ConnectionBar label={t("conn.label")} title={t("conn.toSettings")} onClick={() => app.go("settings")}
      source={{ name: "ChurchTools", connected: ct.loggedIn, detail: ct.loggedIn ? t("conn.loggedInAs", { user: ct.user }) : t("conn.notLoggedIn") }}
      target={{ name: "ProPresenter", connected: ppOk,
        detail: !lib.data ? t("conn.checking") : ppOk ? t("conn.library", { count: lib.data.songDirCount }) : t("conn.noLibrary") }} />
  );
}

/** Hinweis „Update bereit“ unten rechts (02-design.md). „Später“ blendet ihn aus, der Punkt an Einstellungen bleibt. */
function UpdateToast() {
  const { t } = useTranslation();
  const bridge = useBridge();
  const s = useUpdateStatus();
  const [dismissed, setDismissed] = useState("");
  if (!s || !(s.state === "ready" || s.state === "waiting") || dismissed === s.version) return null;
  return (
    <div className="update-toast" role="status" aria-live="polite">
      <p className="update-title">{t("update.title")}</p>
      <p className="update-text">{s.state === "waiting" ? t("update.waiting") : t("update.ready", { version: s.version })}</p>
      <div className="row end">
        <Button variant="quiet" onClick={() => { setDismissed(s.version ?? ""); void bridge.update.later(); }}>{t("update.later")}</Button>
        <Button variant="primary" disabled={s.state === "waiting"} onClick={() => void bridge.update.restartNow()}>{t("update.restart")}</Button>
      </div>
    </div>
  );
}
