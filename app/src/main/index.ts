import { app, BrowserWindow, ipcMain, net, protocol, session, shell } from "electron";
import { readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, normalize, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { IPC } from "../shared/types";
import { isDevVersion } from "../shared/version";
import { Backend, backendCommand } from "./backend";
import { log } from "./log";
import { buildMenu } from "./menu";
import { logsDir } from "./paths";
import { UpdateController, type PlatformUpdater } from "./updater/index";
import { macUpdater } from "./updater/mac";
import { windowsUpdater } from "./updater/win";
import { createMainWindow } from "./window";

const REPO = "joschua8/songbridge";
const APP_URL = "app://songbridge/index.html";
const SMOKE = process.argv.includes("--smoke-test");
const PRERELEASE = process.env.SONGBRIDGE_UPDATE_PRERELEASE === "1";

const rendererDir = join(__dirname, "..", "renderer");
// Nur aus dem Quellcode nötig; gepackt bringt die Programmdatei ihr Symbol selbst mit.
const iconPath = join(__dirname, "..", "..", "build", process.platform === "win32" ? "icon.ico" : "icon.png");

protocol.registerSchemesAsPrivileged([
  { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true } },
]);

if (!SMOKE && !app.requestSingleInstanceLock()) {
  app.quit(); // zweiter Start: das vorhandene Fenster kommt nach vorne (second-instance)
} else {
  main();
}

function main(): void {
  let win: BrowserWindow | null = null;
  const backend = new Backend(
    backendCommand({ packaged: app.isPackaged, resourcesPath: process.resourcesPath, repoRoot: join(__dirname, "..", "..", ".."), platform: process.platform }),
    join(logsDir(), "backend.log"),
  );
  const updates = new UpdateController(app.getVersion(), createPlatformUpdater(), {
    autoEnabled: async () => {
      const r = await backendFetch("/api/update");
      return r.ok ? Boolean(((await r.json()) as { auto?: boolean }).auto ?? true) : true;
    },
    busy: async () => {
      const r = await backendFetch("/api/desktop/busy");
      return r.ok && Boolean(((await r.json()) as { busy?: boolean }).busy);
    },
  }, updateDisabledReason());

  function createPlatformUpdater(): PlatformUpdater | null {
    if (updateDisabledReason()) return null;
    if (process.platform === "win32") return windowsUpdater(PRERELEASE);
    return macUpdater({
      current: app.getVersion(), repo: REPO, prerelease: PRERELEASE, execPath: process.execPath,
      cacheDir: join(app.getPath("userData"), "update"),
      fetch: (url, init) => net.fetch(url, init), quit: () => app.quit(),
    });
  }

  function backendFetch(path: string): Promise<Response> {
    if (!backend.baseUrl) return Promise.reject(new Error("Backend nicht bereit"));
    return net.fetch(backend.baseUrl + path, { headers: { "X-SongBridge-Token": backend.token } });
  }

  const send = (channel: string, payload: unknown) => {
    if (win && !win.isDestroyed()) win.webContents.send(channel, payload);
  };

  // ------------------------------------------------------------------ Backend

  backend.on("status", (s) => {
    log(`Backend: ${s.state}${s.port ? ` (Port ${s.port})` : ""}`);
    send(IPC.backendStatus, s);
    if (!win) return;
    if (s.state === "ready") {
      // Stufe 1: die bisherige Oberfläche kommt vom Backend selbst. Der Token setzt dort einen Cookie.
      void win.loadURL(`${backend.baseUrl}/?token=${backend.token}`);
    } else if (!win.webContents.getURL().startsWith("app://")) {
      void win.loadURL(APP_URL); // Ladebildschirm bzw. Fehlerseite
    }
  });
  updates.on("status", (s) => send(IPC.updateStatus, s));

  // ------------------------------------------------------------------ IPC

  ipcMain.handle(IPC.backendGet, () => backend.status);
  ipcMain.handle(IPC.backendRestart, () => backend.restart());
  ipcMain.handle(IPC.updateGet, () => updates.status);
  ipcMain.handle(IPC.updateCheck, () => updates.check());
  ipcMain.handle(IPC.updateRestart, () => updates.restartNow());
  ipcMain.handle(IPC.updateLater, () => undefined);
  ipcMain.handle(IPC.openLogs, () => shell.openPath(logsDir()));

  // ------------------------------------------------------------------ App

  app.on("second-instance", () => {
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.focus();
  });

  app.whenReady().then(() => {
    app.setAboutPanelOptions({ applicationName: "SongBridge", applicationVersion: app.getVersion(), copyright: "Joschua Süllwold" });
    protocol.handle("app", (req) => {
      const { pathname } = new URL(req.url);
      const file = normalize(join(rendererDir, decodeURIComponent(pathname)));
      if (!file.startsWith(rendererDir + sep)) return new Response("Not found", { status: 404 });
      return net.fetch(pathToFileURL(file).toString());
    });
    setupDownloads();
    buildMenu({
      checkUpdates: () => void updates.check(),
      openLogs: () => void shell.openPath(logsDir()),
      openSettings: () => void win?.webContents.executeJavaScript("typeof showTab === 'function' && showTab('settings')").catch(() => undefined),
    });

    win = createMainWindow(join(__dirname, "..", "preload", "index.js"), app.isPackaged ? undefined : iconPath);
    guardNavigation(win);
    win.on("closed", () => (win = null));
    void win.loadURL(APP_URL);
    backend.start();
    updates.schedule();
    if (SMOKE) smokeTest(win);
  }).catch((err) => log("Start fehlgeschlagen:", err));

  // Fenster schließen beendet SongBridge – auch auf dem Mac (Q10).
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", () => {
    updates.stop();
    updates.onQuit();
    backend.stop();
  });

  // ------------------------------------------------------------------ Hilfen

  function guardNavigation(w: BrowserWindow): void {
    const allowed = (url: string) => url.startsWith("app://songbridge/") || (!!backend.baseUrl && url.startsWith(backend.baseUrl + "/"));
    w.webContents.on("will-navigate", (e, url) => {
      if (allowed(url)) return;
      e.preventDefault();
      if (/^https?:\/\//.test(url)) void shell.openExternal(url);
    });
    w.webContents.setWindowOpenHandler(({ url }) => {
      if (/^https?:\/\//.test(url) && !allowed(url)) void shell.openExternal(url);
      return { action: "deny" };
    });
  }

  /** Downloads (Playlist, ZIP, .pro): Speichern-Dialog mit dem zuletzt benutzten Ordner (F1.5). */
  function setupDownloads(): void {
    const file = join(app.getPath("userData"), "downloads.json");
    let lastDir = join(homedir(), "Downloads");
    try {
      lastDir = (JSON.parse(readFileSync(file, "utf8")) as { dir: string }).dir || lastDir;
    } catch {
      /* erster Download */
    }
    session.defaultSession.on("will-download", (_e, item) => {
      item.setSaveDialogOptions({ defaultPath: join(lastDir, item.getFilename()) });
      item.once("done", (_ev, state) => {
        if (state !== "completed" || !item.getSavePath()) return;
        lastDir = dirname(item.getSavePath());
        try {
          writeFileSync(file, JSON.stringify({ dir: lastDir }));
        } catch {
          /* nicht wichtig */
        }
      });
    });
  }

  /** CI: gepackte App starten, Backend und Oberfläche prüfen, mit Code 0 beenden (sonst 1). */
  function smokeTest(w: BrowserWindow): void {
    const fail = (why: string) => {
      log(`SMOKE FAIL: ${why}`);
      app.exit(1);
    };
    const timer = setTimeout(() => fail(`Zeitüberschreitung, Backend: ${backend.status.state}\n${backend.status.logTail ?? ""}`), 120_000);
    backend.on("status", (s) => s.state === "failed" && fail(`Backend startet nicht:\n${s.logTail ?? ""}`));
    w.webContents.on("did-finish-load", async () => {
      if (!backend.baseUrl || !w.webContents.getURL().startsWith(backend.baseUrl)) return;
      try {
        const config = (await (await backendFetch("/api/config")).json()) as { version?: string };
        const nav = (await w.webContents.executeJavaScript("document.querySelectorAll('.nav-item').length")) as number;
        const bridge = (await w.webContents.executeJavaScript("typeof window.songbridge?.update?.check")) as string;
        if (!config.version) return fail("/api/config ohne Version");
        if (!nav) return fail("Oberfläche ohne Seitenleiste");
        if (bridge !== "function") return fail("Preload-Brücke fehlt");
        clearTimeout(timer);
        log(`SMOKE OK: App ${app.getVersion()}, Backend ${config.version}, ${nav} Menüpunkte`);
        app.exit(0);
      } catch (err) {
        fail(String(err));
      }
    });
  }
}

function updateDisabledReason(): string {
  if (SMOKE) return "Smoke-Test";
  if (!app.isPackaged) return "Aus dem Quellcode gestartet.";
  if (isDevVersion(app.getVersion())) return "Entwickler-Build (develop): keine automatischen Updates.";
  if (process.env.SONGBRIDGE_NO_UPDATE) return "Abgeschaltet (SONGBRIDGE_NO_UPDATE).";
  if (process.platform === "darwin" && process.arch !== "arm64") return "Für Macs mit Intel-Prozessor gibt es keine Updates.";
  if (process.platform !== "win32" && process.platform !== "darwin") return "Für dieses Betriebssystem gibt es keine Updates.";
  return "";
}
