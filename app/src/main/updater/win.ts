import { autoUpdater } from "electron-updater";
import type { UpdateStatus } from "../../shared/types";
import { log } from "../log";
import type { PlatformUpdater } from "./index";

/**
 * Windows: electron-updater mit den GitHub-Releases (Feed aus app-update.yml, das electron-builder schreibt).
 * Lädt im Hintergrund; beim Beenden wird ein geladenes Update automatisch still installiert.
 */
export function windowsUpdater(prerelease: boolean): PlatformUpdater {
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.allowPrerelease = prerelease;
  autoUpdater.logger = { info: (m) => log("[updater]", m), warn: (m) => log("[updater]", m), error: (m) => log("[updater]", m), debug: () => {} };

  return {
    check(report: (patch: Partial<UpdateStatus>) => void) {
      return new Promise<void>((resolve, reject) => {
        const cleanup = () => {
          autoUpdater.off("update-not-available", none);
          autoUpdater.off("update-available", available);
          autoUpdater.off("download-progress", progress);
          autoUpdater.off("update-downloaded", downloaded);
          autoUpdater.off("error", failed);
        };
        const none = () => { cleanup(); resolve(); };
        const available = (info: { version: string }) => report({ state: "downloading", version: info.version, progress: 0 });
        const progress = (p: { percent: number }) => report({ state: "downloading", progress: Math.round(p.percent) });
        const downloaded = (info: { version: string }) => {
          cleanup();
          report({ state: "ready", version: info.version, progress: 100 });
          resolve();
        };
        const failed = (err: Error) => { cleanup(); reject(err); };
        autoUpdater.on("update-not-available", none);
        autoUpdater.on("update-available", available);
        autoUpdater.on("download-progress", progress);
        autoUpdater.on("update-downloaded", downloaded);
        autoUpdater.on("error", failed);
        autoUpdater.checkForUpdates().catch(failed);
      });
    },
    install(relaunch: boolean) {
      autoUpdater.quitAndInstall(true, relaunch); // still installieren, danach (optional) neu starten
    },
    installOnQuit() {
      /* erledigt electron-updater selbst (autoInstallOnAppQuit) */
    },
  };
}
