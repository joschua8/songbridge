// Spielt auf einem Mac ein ganzes Update durch (CI, nach electron-builder): der echte Updater aus src/main/updater/mac.ts
// läuft in Electron, lädt die gebaute ZIP aus release/ und tauscht damit eine „alte“ App in einem Temp-Ordner aus.
// Im Update-Ordner liegt dabei schon der Rest eines gescheiterten Updates.
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { build } from "esbuild";

const release = resolve("release");
const zip = readdirSync(release).find((f) => f.endsWith("-mac-arm64.zip"));
if (!zip) throw new Error("Keine ZIP in release/ – erst electron-builder ausführen.");

const tmp = mkdtempSync(join(tmpdir(), "songbridge-update-"));
const oldApp = join(tmp, "Programme", "SongBridge.app");
const cacheDir = join(tmp, "update");
const marker = join(oldApp, "Contents", "alte-version");
mkdirSync(join(tmp, "Programme"));
const built = join(release, "mac-arm64", "SongBridge.app");
execFileSync("/usr/bin/ditto", [built, oldApp]);
writeFileSync(marker, "");
execFileSync("/usr/bin/ditto", [built, join(cacheDir, "new", "SongBridge.app")]);

const main = `
import { createReadStream, readFileSync } from "node:fs";
import { Readable } from "node:stream";
import { app } from "electron";
import { load } from "js-yaml";
import { macUpdater } from "./src/main/updater/mac";
const release = ${JSON.stringify(release)}, zip = ${JSON.stringify(zip)};
const yml = readFileSync(release + "/latest-mac.yml", "utf8").replace(/^version: .*$/m, "version: 9999.1.1");
const feed = load(yml);
const assets = [
  { name: "latest-mac.yml", browser_download_url: "test:yml", size: yml.length },
  { name: zip, browser_download_url: "test:zip", size: feed.files.find((f) => f.url === zip).size },
];
const fetch = async (url) => {
  if (url === "test:yml") return new Response(yml);
  if (url === "test:zip") return new Response(Readable.toWeb(createReadStream(release + "/" + zip)));
  return Response.json({ tag_name: "v9999.1.1", html_url: "", prerelease: false, assets });
};
const fail = (err) => { console.error(err); app.exit(1); };
app.whenReady().then(async () => {
  let state;
  const updater = macUpdater({
    current: "1.0.0", repo: "test/test", prerelease: false, fetch, quit: () => app.exit(0),
    execPath: ${JSON.stringify(join(oldApp, "Contents/MacOS/SongBridge"))}, cacheDir: ${JSON.stringify(cacheDir)},
  });
  await updater.check((patch) => { state = patch.state ?? state; });
  if (state !== "ready") throw new Error("Update nicht bereit: " + state);
  updater.installOnQuit();
  app.exit(0);
}).catch(fail);
`;
const outfile = join(tmp, "main.cjs");
await build({
  stdin: { contents: main, resolveDir: process.cwd(), loader: "ts" },
  bundle: true, platform: "node", format: "cjs", target: "node22", external: ["electron"], outfile,
});
const electron = createRequire(import.meta.url)("electron");
const res = spawnSync(electron, [outfile], { stdio: "inherit", timeout: 180_000 });
if (res.status !== 0) throw new Error(`Updater endete mit ${res.status ?? res.signal}`);

// Der Austausch läuft in einem eigenen Skript, nachdem Electron beendet ist.
for (let i = 0; i < 60 && (existsSync(marker) || !existsSync(oldApp) || existsSync(join(cacheDir, "old.app"))); i++) {
  await new Promise((r) => setTimeout(r, 500));
}
if (existsSync(marker) || !existsSync(oldApp)) throw new Error("Die App wurde nicht ausgetauscht.");
execFileSync("/usr/bin/codesign", ["--verify", "--deep", oldApp], { stdio: "inherit" });
execFileSync(join(oldApp, "Contents/MacOS/SongBridge"), ["--smoke-test"], {
  stdio: "inherit",
  env: { ...process.env, SONGBRIDGE_DATA: join(tmp, "daten") },
});
console.log("UPDATE OK:", readFileSync(join(release, "latest-mac.yml"), "utf8").split("\n")[0]);
