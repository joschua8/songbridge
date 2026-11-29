// Shared helpers for the browser end-to-end scripts in this folder (node tests/e2e/test_*.mjs).
//
// startSongBridge() starts SongBridge on a free port with a temporary data folder (one fixture song
// plus optional extra files) and returns {base, data, stop}. stop() ends the server and removes the folder.
// Env: PYTHON (default: python3).
import {spawn} from "node:child_process";
import {mkdtempSync, mkdirSync, copyFileSync, rmSync, writeFileSync} from "node:fs";
import {createRequire} from "node:module";
import {createServer} from "node:net";
import {tmpdir} from "node:os";
import {join, dirname} from "node:path";
import {fileURLToPath} from "node:url";

const require = createRequire(import.meta.url);
export const {chromium} = require("playwright");

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

const freePort = () => new Promise(res => {
  const s = createServer().listen(0, "127.0.0.1", () => { const {port} = s.address(); s.close(() => res(port)); });
});

async function waitUp(base, proc) {
  for (let i = 0; i < 100; i++) {
    if (proc.exitCode !== null) throw new Error("SongBridge exited early");
    try { if ((await fetch(base + "/api/export/settings")).ok) return; } catch {}
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error("SongBridge did not start");
}

// files: {"app_settings.json": {...} | "text", ...} – written into the data folder before the start.
export async function startSongBridge({files = {}} = {}) {
  const data = mkdtempSync(join(tmpdir(), "sb-e2e-"));
  mkdirSync(join(data, "songs"));
  copyFileSync(join(ROOT, "tests/fixtures/sng/einsprachig.sng"), join(data, "songs/einsprachig.sng"));
  for (const [name, content] of Object.entries(files))
    writeFileSync(join(data, name), typeof content === "string" ? content : JSON.stringify(content, null, 2));
  const port = await freePort(), base = `http://127.0.0.1:${port}`;
  const server = spawn(process.env.PYTHON || "python3", ["-m", "songbridge", "--no-browser", "--port", String(port)], {
    cwd: ROOT, env: {...process.env, SONGBRIDGE_DATA: data, SONGBRIDGE_NO_UPDATE: "1"}, stdio: ["ignore", "ignore", "inherit"],
  });
  const stop = () => { server.kill(); rmSync(data, {recursive: true, force: true}); };
  try { await waitUp(base, server); } catch (err) { stop(); throw err; }
  return {base, data, stop};
}

// Collects console errors and uncaught page errors; logs every HTTP response >= 400.
// ignore(msg): true for an expected console error (e.g. the browser's note on an intended 400 answer).
export function watchPage(page, {ignore = () => false} = {}) {
  const errors = [];
  page.on("console", m => { if (m.type() === "error" && !ignore(m)) errors.push(m.text()); });
  page.on("pageerror", e => errors.push(String(e)));
  page.on("response", r => { if (r.status() >= 400) console.log("HTTP", r.status(), r.request().method(), r.url()); });
  return errors;
}

// Opens the app and switches to a view once the start-up code has shown its first view (otherwise the
// start-up's own showTab() could switch back to "Lieder" after ours). Needs a fresh browser context.
export async function openView(page, base, view) {
  await page.goto(base + "/");
  await page.waitForFunction(() => typeof showTab === "function" && localStorage.getItem("tab") !== null);
  await page.evaluate(v => showTab(v), view);
}
