import { contextBridge, ipcRenderer } from "electron";
import { IPC, type BackendStatus, type SongBridgeBridge, type UpdateStatus } from "../shared/types";
import { mountUpdateToast } from "./toast";

function subscribe<T>(channel: string, cb: (value: T) => void): () => void {
  const listener = (_e: unknown, value: T) => cb(value);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.off(channel, listener);
}

const bridge: SongBridgeBridge = {
  app: { platform: process.platform },
  backend: {
    status: () => ipcRenderer.invoke(IPC.backendGet) as Promise<BackendStatus>,
    onStatus: (cb) => subscribe(IPC.backendStatus, cb),
    restart: () => ipcRenderer.invoke(IPC.backendRestart) as Promise<void>,
  },
  update: {
    status: () => ipcRenderer.invoke(IPC.updateGet) as Promise<UpdateStatus>,
    onStatus: (cb) => subscribe(IPC.updateStatus, cb),
    check: () => ipcRenderer.invoke(IPC.updateCheck) as Promise<void>,
    restartNow: () => ipcRenderer.invoke(IPC.updateRestart) as Promise<void>,
    later: () => ipcRenderer.invoke(IPC.updateLater) as Promise<void>,
  },
  openLogs: () => ipcRenderer.invoke(IPC.openLogs) as Promise<void>,
};

contextBridge.exposeInMainWorld("songbridge", bridge);

// Stufe 1: Die bisherige Oberfläche (vom Backend, http://127.0.0.1) kennt den Update-Hinweis noch nicht –
// er wird hier eingeblendet. Die neue React-Oberfläche (app://) zeigt ihn selbst.
if (location.protocol === "http:") {
  window.addEventListener("DOMContentLoaded", () => mountUpdateToast(document, bridge.update));
}
