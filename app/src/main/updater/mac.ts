import { spawn, execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { createWriteStream, writeFileSync } from "node:fs";
import { access, constants, mkdir } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { promisify } from "node:util";
import { load } from "js-yaml";
import type { UpdateStatus } from "../../shared/types";
import { compareVersions } from "../../shared/version";
import { log } from "../log";
import type { PlatformUpdater } from "./index";

const run = promisify(execFile);

export interface Release {
  tag_name: string;
  html_url: string;
  prerelease: boolean;
  draft?: boolean;
  assets: { name: string; browser_download_url: string; size: number }[];
}

export interface MacFeed {
  version: string;
  files: { url: string; sha512: string; size?: number }[];
}

export type Fetch = (url: string, init?: { headers?: Record<string, string> }) => Promise<Response>;

/** Neuestes Release (oder mit Vorabversionen das neueste überhaupt) von GitHub. */
export async function latestRelease(fetchFn: Fetch, repo: string, prerelease: boolean): Promise<Release | null> {
  const headers = { Accept: "application/vnd.github+json", "User-Agent": "SongBridge" };
  if (!prerelease) {
    const res = await fetchFn(`https://api.github.com/repos/${repo}/releases/latest`, { headers });
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`GitHub antwortet mit ${res.status}`);
    return (await res.json()) as Release;
  }
  const res = await fetchFn(`https://api.github.com/repos/${repo}/releases?per_page=10`, { headers });
  if (!res.ok) throw new Error(`GitHub antwortet mit ${res.status}`);
  return ((await res.json()) as Release[]).find((r) => !r.draft) ?? null;
}

/** Aus Release und latest-mac.yml: Version, ZIP-Adresse und Prüfsumme – oder null, wenn nichts Neueres da ist. */
export function pickMacUpdate(release: Release, feed: MacFeed, current: string) {
  if (compareVersions(feed.version, current) <= 0) return null;
  const file = feed.files.find((f) => f.url.endsWith(".zip"));
  if (!file) throw new Error("Im Release fehlt die ZIP für den Mac.");
  const asset = release.assets.find((a) => a.name === file.url);
  if (!asset) throw new Error(`Datei ${file.url} fehlt im Release.`);
  return { version: feed.version, url: asset.browser_download_url, sha512: file.sha512, size: asset.size, page: release.html_url };
}

/** Pfad des laufenden .app-Bündels (…/SongBridge.app/Contents/MacOS/SongBridge -> …/SongBridge.app). */
export const appBundlePath = (execPath: string) => resolve(execPath, "../../..");

/**
 * Löscht Dateien und Ordner über /bin/rm. Nicht mit fs.rm: Electron behandelt app.asar darin wie einen Ordner, lässt
 * die Datei liegen und bricht mit ENOTEMPTY ab, sobald ein altes, entpacktes Update im Ordner steckt.
 */
const remove = (path: string) => run("/bin/rm", ["-rf", path]);

/** Shell-Skript, das nach dem Beenden der App das .app-Bündel austauscht und sie optional neu öffnet. */
export function swapScript(opts: { pid: number; current: string; next: string; trash: string; relaunch: boolean }): string {
  const q = (s: string) => `'${s.replace(/'/g, `'\\''`)}'`;
  return [
    "#!/bin/bash",
    `while kill -0 ${opts.pid} 2>/dev/null; do sleep 0.3; done`,
    `rm -rf ${q(opts.trash)}`,
    `mv ${q(opts.current)} ${q(opts.trash)} || exit 1`,
    `if ! mv ${q(opts.next)} ${q(opts.current)}; then mv ${q(opts.trash)} ${q(opts.current)}; exit 1; fi`,
    `rm -rf ${q(opts.trash)}`,
    opts.relaunch ? `open ${q(opts.current)}` : "",
    "",
  ].join("\n");
}

/**
 * macOS ohne Apple-Entwicklerkonto (Entscheidung Q3): Electrons eigener Updater (Squirrel.Mac) verlangt eine
 * Signatur. Deshalb: ZIP selbst laden, Prüfsumme prüfen, entpacken, Quarantäne entfernen, Signatur (ad hoc)
 * prüfen und das .app-Bündel nach dem Beenden austauschen – nach dem Muster des früheren updater.py.
 */
export function macUpdater(opts: {
  current: string;
  repo: string;
  prerelease: boolean;
  execPath: string;
  cacheDir: string;
  fetch: Fetch;
  quit: () => void;
}): PlatformUpdater {
  const bundle = appBundlePath(opts.execPath);
  let staged: string | null = null;

  const writable = async () => {
    try {
      await access(dirname(bundle), constants.W_OK);
      await access(bundle, constants.W_OK);
      return true;
    } catch {
      return false;
    }
  };

  const swap = (relaunch: boolean) => {
    if (!staged) return;
    const script = join(opts.cacheDir, "swap.sh");
    const body = swapScript({ pid: process.pid, current: bundle, next: staged, trash: join(opts.cacheDir, "old.app"), relaunch });
    // synchron: beim Beenden bleibt keine Zeit für asynchrone Arbeit. Das Skript wartet, bis dieser Prozess weg ist.
    writeFileSync(script, body, { mode: 0o755 });
    spawn("/bin/bash", [script], { detached: true, stdio: "ignore" }).unref();
    staged = null;
    if (relaunch) opts.quit();
  };

  return {
    async check(report: (patch: Partial<UpdateStatus>) => void) {
      const release = await latestRelease(opts.fetch, opts.repo, opts.prerelease);
      if (!release) return;
      const yml = release.assets.find((a) => a.name === "latest-mac.yml");
      if (!yml) return; // Release ohne Mac-App (z. B. noch die alte Python-Version)
      const feedRes = await opts.fetch(yml.browser_download_url);
      if (!feedRes.ok) throw new Error(`latest-mac.yml: ${feedRes.status}`);
      const update = pickMacUpdate(release, load(await feedRes.text()) as MacFeed, opts.current);
      if (!update) return;
      if (!(await writable())) {
        report({ state: "manual", version: update.version, manualUrl: update.page });
        return;
      }
      report({ state: "downloading", version: update.version, progress: 0 });
      await remove(opts.cacheDir);
      await mkdir(opts.cacheDir, { recursive: true });
      const zip = join(opts.cacheDir, "update.zip");
      const res = await opts.fetch(update.url);
      if (!res.ok || !res.body) throw new Error(`Download fehlgeschlagen (${res.status})`);
      const hash = createHash("sha512");
      const out = createWriteStream(zip);
      let done = 0;
      let lastPct = -1;
      for await (const chunk of res.body as unknown as AsyncIterable<Uint8Array>) {
        hash.update(chunk);
        if (!out.write(chunk)) await new Promise<void>((r) => out.once("drain", () => r()));
        done += chunk.length;
        const pct = update.size ? Math.floor((done / update.size) * 100) : 0;
        if (pct !== lastPct) report({ progress: (lastPct = pct) });
      }
      await new Promise<void>((r, j) => out.end((err?: Error | null) => (err ? j(err) : r())));
      if (hash.digest("base64") !== update.sha512) throw new Error("Prüfsumme des Updates stimmt nicht.");
      const unpacked = join(opts.cacheDir, "new");
      await run("/usr/bin/ditto", ["-x", "-k", zip, unpacked]);
      const app = join(unpacked, "SongBridge.app");
      await run("/usr/bin/xattr", ["-dr", "com.apple.quarantine", app]).catch(() => undefined);
      await run("/usr/bin/codesign", ["--verify", "--deep", app]);
      await remove(zip);
      staged = app;
      log(`Mac-Update ${update.version} bereit: ${app}`);
      report({ state: "ready", progress: 100 });
    },
    install: (relaunch) => swap(relaunch),
    installOnQuit: () => swap(false),
  };
}
