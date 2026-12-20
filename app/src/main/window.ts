import { app, BrowserWindow, screen } from "electron";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

interface Bounds { x?: number; y?: number; width: number; height: number; maximized?: boolean }

const MIN = { width: 1024, height: 680 };
const file = () => join(app.getPath("userData"), "window.json");

function load(): Bounds {
  try {
    const b = JSON.parse(readFileSync(file(), "utf8")) as Bounds;
    // nur übernehmen, wenn das Fenster noch auf einem vorhandenen Bildschirm liegt
    const visible = b.x === undefined || screen.getAllDisplays().some(({ workArea: w }) =>
      b.x! < w.x + w.width - 100 && b.x! + b.width > w.x + 100 && b.y! >= w.y - 20 && b.y! < w.y + w.height - 100);
    if (visible && b.width >= MIN.width && b.height >= MIN.height) return b;
  } catch {
    /* erster Start */
  }
  return { width: 1280, height: 820 };
}

/** Hauptfenster mit gespeicherter Größe und Position (F1.4). */
export function createMainWindow(preload: string, icon?: string): BrowserWindow {
  const b = load();
  const win = new BrowserWindow({
    x: b.x, y: b.y, width: b.width, height: b.height,
    minWidth: MIN.width, minHeight: MIN.height,
    show: false,
    backgroundColor: "#010102", // canvas: kein weißes Aufblitzen beim Start
    title: "SongBridge",
    icon,
    webPreferences: { preload, contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  if (b.maximized) win.maximize();
  win.once("ready-to-show", () => win.show());
  const save = () => {
    if (win.isDestroyed()) return;
    const n = win.getNormalBounds();
    try {
      writeFileSync(file(), JSON.stringify({ ...n, maximized: win.isMaximized() }));
    } catch {
      /* nicht wichtig */
    }
  };
  win.on("close", save);
  return win;
}
