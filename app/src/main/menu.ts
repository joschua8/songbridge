import { app, Menu, shell, type MenuItemConstructorOptions } from "electron";

export type MenuLanguage = "de" | "en";

const TEXTS = {
  de: {
    about: "Über SongBridge", updates: "Nach Updates suchen …", settings: "Einstellungen …", hide: "SongBridge ausblenden",
    hideOthers: "Andere ausblenden", unhide: "Alle einblenden", quitMac: "SongBridge beenden", file: "Datei", quit: "Beenden",
    edit: "Bearbeiten", undo: "Widerrufen", redo: "Wiederholen", cut: "Ausschneiden", copy: "Kopieren", paste: "Einsetzen",
    selectAll: "Alles auswählen", view: "Ansicht", reload: "Neu laden", resetZoom: "Originalgröße", zoomIn: "Vergrößern",
    zoomOut: "Verkleinern", fullscreen: "Vollbild", devtools: "Entwicklerwerkzeuge", help: "Hilfe", guide: "Anleitung",
    logs: "Protokolle öffnen", guideUrl: "https://github.com/joschua8/songbridge/blob/master/docs/ANLEITUNG.md",
  },
  en: {
    about: "About SongBridge", updates: "Check for updates …", settings: "Settings …", hide: "Hide SongBridge",
    hideOthers: "Hide others", unhide: "Show all", quitMac: "Quit SongBridge", file: "File", quit: "Quit",
    edit: "Edit", undo: "Undo", redo: "Redo", cut: "Cut", copy: "Copy", paste: "Paste",
    selectAll: "Select all", view: "View", reload: "Reload", resetZoom: "Actual size", zoomIn: "Zoom in",
    zoomOut: "Zoom out", fullscreen: "Full screen", devtools: "Developer tools", help: "Help", guide: "Guide",
    logs: "Open logs", guideUrl: "https://github.com/joschua8/songbridge/blob/master/docs/GUIDE.md",
  },
} as const;

export const menuTexts = (lang: MenuLanguage) => TEXTS[lang];

/** Schlankes Menü (F1.7) in der eingestellten Sprache. Wird beim Umschalten neu gebaut. */
export function buildMenu(lang: MenuLanguage, actions: { checkUpdates: () => void; openLogs: () => void; openSettings: () => void }): void {
  const x = TEXTS[lang];
  const isMac = process.platform === "darwin";
  const about: MenuItemConstructorOptions = { label: x.about, role: "about" };
  const updates: MenuItemConstructorOptions = { label: x.updates, click: actions.checkUpdates };
  const settings: MenuItemConstructorOptions = { label: x.settings, accelerator: "CmdOrCtrl+,", click: actions.openSettings };
  const template: MenuItemConstructorOptions[] = [
    ...(isMac
      ? [{ label: "SongBridge", submenu: [about, updates, { type: "separator" }, settings, { type: "separator" },
          { role: "hide", label: x.hide }, { role: "hideOthers", label: x.hideOthers },
          { role: "unhide", label: x.unhide }, { type: "separator" },
          { role: "quit", label: x.quitMac }] } as MenuItemConstructorOptions]
      : [{ label: x.file, submenu: [settings, { type: "separator" }, { role: "quit", label: x.quit }] } as MenuItemConstructorOptions]),
    { label: x.edit, submenu: [
      { role: "undo", label: x.undo }, { role: "redo", label: x.redo }, { type: "separator" },
      { role: "cut", label: x.cut }, { role: "copy", label: x.copy }, { role: "paste", label: x.paste },
      { role: "selectAll", label: x.selectAll }] },
    { label: x.view, submenu: [
      { role: "reload", label: x.reload }, { type: "separator" },
      { role: "resetZoom", label: x.resetZoom }, { role: "zoomIn", label: x.zoomIn }, { role: "zoomOut", label: x.zoomOut },
      { type: "separator" }, { role: "togglefullscreen", label: x.fullscreen },
      ...(app.isPackaged ? [] : [{ role: "toggleDevTools", label: x.devtools } as MenuItemConstructorOptions])] },
    { label: x.help, role: "help", submenu: [
      ...(isMac ? [] : [about, updates, { type: "separator" } as MenuItemConstructorOptions]),
      { label: x.guide, click: () => void shell.openExternal(x.guideUrl) },
      { label: x.logs, click: actions.openLogs }] },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}
