import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

/** Datenordner wie im Backend (songbridge/paths.py): SONGBRIDGE_DATA bzw. ~/SongBridge oder frühere Namen. */
export function dataDir(env: NodeJS.ProcessEnv = process.env, home = homedir()): string {
  const fromEnv = ["SONGBRIDGE_DATA", "LIEDBRUECKE_DATA", "LIEDERVERWALTUNG_DATA"].map((k) => env[k]).find(Boolean);
  if (fromEnv) return fromEnv.replace(/^~(?=$|[\\/])/, home);
  const dirs = ["SongBridge", "Liedbruecke", "Liederverwaltung"].map((n) => join(home, n));
  return dirs.find((d) => existsSync(d)) ?? dirs[0];
}

export const logsDir = (env?: NodeJS.ProcessEnv, home?: string) => join(dataDir(env, home), "logs");
