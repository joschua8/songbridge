// Oberfläche im Browser entwickeln: startet das Python-Backend und den Vite-Dev-Server zusammen.
//   npm run web            → http://localhost:5173
// Python: SONGBRIDGE_PYTHON, sonst ../.venv/bin/python (falls vorhanden), sonst python3.
// Port der Oberfläche: SONGBRIDGE_WEB_PORT (Standard 5173). Strg+C beendet beides.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

const appDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = resolve(appDir, "..");
const webPort = Number(process.env.SONGBRIDGE_WEB_PORT || 5173);
const origin = `http://localhost:${webPort}`;
const token = randomBytes(24).toString("hex");

const venv = join(repoRoot, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.SONGBRIDGE_PYTHON || (existsSync(venv) ? venv : process.platform === "win32" ? "python" : "python3");

console.log(`[web] Backend starten (${python}) …`);
const backend = spawn(python, ["-m", "songbridge", "--desktop", "--port", "0", "--token", token, "--watch-stdin"], {
  cwd: repoRoot,
  env: { ...process.env, SONGBRIDGE_DEV_ORIGIN: origin },
  stdio: ["pipe", "pipe", "inherit"],
});

let vite;
const stop = async (code = 0) => {
  backend.stdin.end(); // --watch-stdin: Backend beendet sich
  backend.kill();
  if (vite) await vite.close();
  process.exit(code);
};
process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));
backend.on("exit", (code) => {
  console.error(`[web] Backend beendet (Code ${code}).`);
  void stop(code || 1);
});

const port = await new Promise((resolvePort, reject) => {
  const timer = setTimeout(() => reject(new Error("Backend nicht bereit nach 60 s")), 60_000);
  createInterface({ input: backend.stdout }).on("line", (line) => {
    if (line.startsWith("SONGBRIDGE_READY ")) {
      clearTimeout(timer);
      resolvePort(JSON.parse(line.slice("SONGBRIDGE_READY ".length)).port);
    } else {
      console.log(`[backend] ${line}`);
    }
  });
}).catch((err) => {
  console.error(`[web] ${err.message}`);
  return stop(1);
});
console.log(`[web] Backend bereit auf Port ${port}.`);

process.env.VITE_SONGBRIDGE_PORT = String(port);
process.env.VITE_SONGBRIDGE_TOKEN = token;
vite = await createServer({
  configFile: join(appDir, "vite.config.mts"),
  server: { host: "localhost", port: webPort, strictPort: true, open: true },
});
await vite.listen();
vite.printUrls();
