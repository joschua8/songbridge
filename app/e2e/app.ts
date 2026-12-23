// Startet SongBridge wie beim Benutzer, aber mit eigenem, leerem Datenordner und eigener ProPresenter-Bibliothek.
import { _electron, test as base, expect, type ElectronApplication, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const appDir = resolve(__dirname, "..");
export const repo = resolve(appDir, "..");
const venv = join(repo, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.SONGBRIDGE_PYTHON || (existsSync(venv) ? venv : process.platform === "win32" ? "python" : "python3");

/** Python mit den Test-Hilfen aus tests/ ausführen; print(json.dumps(…)) ist das Ergebnis. */
export function py<T>(code: string, ...args: string[]): T {
  const path = [repo, join(repo, "tests")].join(process.platform === "win32" ? ";" : ":");
  const out = execFileSync(python, ["-c", `import json, sys\nfrom pathlib import Path\n${code}`, ...args],
    { cwd: repo, encoding: "utf8", env: { ...process.env, PYTHONPATH: path, PYTHONIOENCODING: "utf-8" } });
  return JSON.parse(out) as T;
}

export interface SongBridge { app: ElectronApplication; page: Page; dir: string; library: string; downloads: string }

export const test = base.extend<{ sb: SongBridge }>({
  sb: async ({}, use, info) => { // eslint-disable-line no-empty-pattern
    const dir = mkdtempSync(join(tmpdir(), "songbridge-e2e-"));
    const data = join(dir, "daten"), downloads = join(dir, "downloads"), library = join(dir, "ProPresenter", "Libraries", "Songs");
    for (const d of [data, downloads, library]) mkdirSync(d, { recursive: true });
    writeFileSync(join(data, "app_settings.json"), JSON.stringify({ language: "de" }));
    const app = await _electron.launch({
      // Linux in der CI erlaubt die Chromium-Sandbox nicht
      args: [appDir, `--user-data-dir=${join(dir, "electron")}`, ...(process.platform === "linux" ? ["--no-sandbox"] : [])],
      env: {
        ...process.env as Record<string, string>, SONGBRIDGE_DATA: data, SONGBRIDGE_PYTHON: python,
        PYTHON_KEYRING_BACKEND: "keyring.backends.null.Keyring", // nie den echten Schlüsselbund anfassen
        NO_PROXY: "127.0.0.1,localhost", no_proxy: "127.0.0.1,localhost",
      },
    });
    // Statt des Speichern-Dialogs direkt in den Testordner
    await app.evaluate(({ session }, folder) => {
      session.defaultSession.on("will-download", (_e, item) => item.setSavePath(`${folder}/${item.getFilename()}`));
    }, downloads);
    const page = await app.firstWindow();
    const problems: string[] = [];
    page.on("pageerror", (err) => problems.push(String(err)));
    try {
      await expect(page.locator(".sb-nav").first()).toBeVisible({ timeout: 60_000 });
      await use({ app, page, dir, library, downloads });
      if (info.status !== info.expectedStatus) await info.attach("fenster", { body: await page.screenshot(), contentType: "image/png" });
      expect(problems, "Fehler in der Oberfläche").toEqual([]);
    } finally {
      await app.close();
      rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    }
  },
});

export const nav = (page: Page, id: string) => page.locator(`.sb-nav[data-nav="${id}"]`).click();

/** Einstellungen → Ordner der ProPresenter-Lieder-Bibliothek eintragen. */
export async function setLibrary({ page, library }: SongBridge) {
  await nav(page, "settings");
  const row = page.locator(".path-row").filter({ has: page.getByLabel("Lieder-Bibliothek", { exact: true }) });
  await row.locator("input").fill(library);
  await row.getByRole("button", { name: "Übernehmen" }).click();
  await expect(page.getByText("Gespeichert", { exact: true })).toBeVisible();
}

export { expect };
