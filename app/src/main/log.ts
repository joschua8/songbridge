import { appendFileSync, mkdirSync, renameSync, statSync } from "node:fs";
import { join } from "node:path";
import { logsDir } from "./paths";

const MAX = 1_000_000;
let file = "";

/** Einfaches Protokoll des Main-Prozesses: <Datenordner>/logs/main.log (eine Vorgängerdatei main.log.1). */
export function log(...parts: unknown[]): void {
  const line = `${new Date().toISOString()} ${parts.map((p) => (p instanceof Error ? p.stack : String(p))).join(" ")}\n`;
  try {
    if (!file) {
      mkdirSync(logsDir(), { recursive: true });
      file = join(logsDir(), "main.log");
    }
    try {
      if (statSync(file).size > MAX) renameSync(file, `${file}.1`);
    } catch {
      /* Datei gibt es noch nicht */
    }
    appendFileSync(file, line);
  } catch {
    /* Protokoll darf nie die App stören */
  }
  if (!process.env.SONGBRIDGE_QUIET) process.stdout.write(line);
}
