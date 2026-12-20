// Gemeinsame Typen für Main-Prozess, Preload und Oberfläche.

export type UpdateState =
  | "disabled" // Entwickler-Build oder abgeschaltet
  | "idle" // aktuell
  | "checking"
  | "downloading"
  | "ready" // geladen, wird bei „Neu starten“ oder beim Beenden installiert
  | "waiting" // „Neu starten“ gedrückt, wartet auf eine laufende Aktion
  | "manual" // Mac ohne Schreibrechte: nur Link zum Herunterladen
  | "error";

export interface UpdateStatus {
  state: UpdateState;
  current: string;
  version?: string;
  progress?: number; // 0–100
  error?: string;
  reason?: string; // warum abgeschaltet
  manualUrl?: string;
  checkedAt?: number; // ms
  auto: boolean;
}

export type BackendState = "starting" | "ready" | "restarting" | "failed";

export interface BackendStatus {
  state: BackendState;
  port?: number;
  token?: string;
  logFile: string;
  logTail?: string;
  slow?: boolean;
}

export interface SongBridgeBridge {
  app: { platform: string };
  backend: {
    status(): Promise<BackendStatus>;
    onStatus(cb: (s: BackendStatus) => void): () => void;
    restart(): Promise<void>;
  };
  update: {
    status(): Promise<UpdateStatus>;
    onStatus(cb: (s: UpdateStatus) => void): () => void;
    check(): Promise<void>;
    restartNow(): Promise<void>;
    later(): Promise<void>;
  };
  openLogs(): Promise<void>;
}

export const IPC = {
  backendStatus: "backend:status",
  backendGet: "backend:get",
  backendRestart: "backend:restart",
  updateStatus: "update:status",
  updateGet: "update:get",
  updateCheck: "update:check",
  updateRestart: "update:restart",
  updateLater: "update:later",
  openLogs: "app:open-logs",
} as const;
