import { app, Menu, shell, type MenuItemConstructorOptions } from "electron";

/** Schlankes Menü (F1.7). Texte vorerst Deutsch; Englisch kommt mit Stufe 3. */
export function buildMenu(actions: { checkUpdates: () => void; openLogs: () => void; openSettings: () => void }): void {
  const isMac = process.platform === "darwin";
  const about: MenuItemConstructorOptions = { label: "Über SongBridge", role: "about" };
  const updates: MenuItemConstructorOptions = { label: "Nach Updates suchen …", click: actions.checkUpdates };
  const settings: MenuItemConstructorOptions = { label: "Einstellungen …", accelerator: "CmdOrCtrl+,", click: actions.openSettings };
  const template: MenuItemConstructorOptions[] = [
    ...(isMac
      ? [{ label: "SongBridge", submenu: [about, updates, { type: "separator" }, settings, { type: "separator" },
          { role: "hide", label: "SongBridge ausblenden" }, { role: "hideOthers", label: "Andere ausblenden" },
          { role: "unhide", label: "Alle einblenden" }, { type: "separator" },
          { role: "quit", label: "SongBridge beenden" }] } as MenuItemConstructorOptions]
      : [{ label: "Datei", submenu: [settings, { type: "separator" }, { role: "quit", label: "Beenden" }] } as MenuItemConstructorOptions]),
    { label: "Bearbeiten", submenu: [
      { role: "undo", label: "Widerrufen" }, { role: "redo", label: "Wiederholen" }, { type: "separator" },
      { role: "cut", label: "Ausschneiden" }, { role: "copy", label: "Kopieren" }, { role: "paste", label: "Einsetzen" },
      { role: "selectAll", label: "Alles auswählen" }] },
    { label: "Ansicht", submenu: [
      { role: "reload", label: "Neu laden" }, { type: "separator" },
      { role: "resetZoom", label: "Originalgröße" }, { role: "zoomIn", label: "Vergrößern" }, { role: "zoomOut", label: "Verkleinern" },
      { type: "separator" }, { role: "togglefullscreen", label: "Vollbild" },
      ...(app.isPackaged ? [] : [{ role: "toggleDevTools", label: "Entwicklerwerkzeuge" } as MenuItemConstructorOptions])] },
    { label: "Hilfe", role: "help", submenu: [
      ...(isMac ? [] : [about, updates, { type: "separator" } as MenuItemConstructorOptions]),
      { label: "Anleitung", click: () => void shell.openExternal("https://github.com/joschua8/songbridge/blob/master/docs/ANLEITUNG.md") },
      { label: "Protokolle öffnen", click: actions.openLogs }] },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}
