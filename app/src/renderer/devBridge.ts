// Ersatz für die Preload-Brücke, wenn die Oberfläche im normalen Browser läuft (`npm run web`).
// Port und Zugangsschlüssel des Backends setzt scripts/web.mjs als VITE_SONGBRIDGE_PORT / VITE_SONGBRIDGE_TOKEN.
// Updates, Logs-Ordner und Backend-Neustart gibt es hier nicht.
import type { BackendStatus, SongBridgeBridge, UpdateStatus } from "../shared/types";

export function createDevBridge(): SongBridgeBridge {
  const port = Number(import.meta.env.VITE_SONGBRIDGE_PORT);
  const token = import.meta.env.VITE_SONGBRIDGE_TOKEN as string | undefined;
  const backend: BackendStatus =
    port && token
      ? { state: "ready", port, token, logFile: "(Terminal von npm run web)" }
      : {
          state: "failed",
          logFile: "(Terminal)",
          logTail: "Kein Backend: Oberfläche im Browser bitte mit `npm run web` starten.",
        };
  const update: UpdateStatus = { state: "disabled", current: "dev", reason: "dev", auto: false };
  const platform = /Mac/i.test(navigator.platform) ? "darwin" : /Win/i.test(navigator.platform) ? "win32" : "linux";
  const noop = () => () => {};
  return {
    app: {
      platform,
      locale: async () => navigator.language,
      setLanguage: async () => {},
      onOpenSettings: noop,
    },
    backend: {
      status: async () => backend,
      onStatus: noop,
      restart: async () => location.reload(),
    },
    update: {
      status: async () => update,
      onStatus: noop,
      check: async () => {},
      restartNow: async () => {},
      later: async () => {},
      setAuto: async () => {},
    },
    openLogs: async () => {},
  };
}
