// Prüft die Übersetzungen: gleiche Schlüssel in beiden Sprachen, jeder benutzte Schlüssel existiert,
// und die Schreibregeln (keine Ausrufezeichen, feste Begriffe) werden eingehalten.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import de from "./de.json";
import en from "./en.json";
import { languageFromLocale } from ".";

type Tree = { [k: string]: string | string[] | Tree };
function flat(t: Tree, prefix = "", out: Record<string, string | string[]> = {}) {
  for (const [k, v] of Object.entries(t)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (typeof v === "string" || Array.isArray(v)) out[key] = v;
    else flat(v, key, out);
  }
  return out;
}
const DE = flat(de as Tree);
const EN = flat(en as Tree);
const base = (k: string) => k.replace(/_(one|other)$/, "");
const has = (dict: Record<string, unknown>, k: string) => k in dict || `${k}_other` in dict;

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.tsx?$/.test(f) && !/\.test\./.test(f) ? [p] : [];
  });
}
const SRC = sources(join(__dirname, "../renderer")).map((p) => readFileSync(p, "utf8")).join("\n");

describe("Übersetzungen", () => {
  it("Deutsch und Englisch haben dieselben Schlüssel", () => {
    expect(Object.keys(EN).sort()).toEqual(Object.keys(DE).sort());
  });

  it("Mehrzahl-Schlüssel kommen immer paarweise", () => {
    for (const k of Object.keys(DE)) {
      if (k.endsWith("_one")) expect(DE, k).toHaveProperty([`${base(k)}_other`]);
      if (k.endsWith("_other")) expect(DE, k).toHaveProperty([`${base(k)}_one`]);
    }
  });

  it("jeder feste Schlüssel im Code existiert", () => {
    const used = [...SRC.matchAll(/(?:\bt\(\s*|i18nKey=)"([a-zA-Z]+\.[\w.-]+)"/g)].map((m) => m[1]);
    expect(used.length).toBeGreaterThan(300);
    const missing = [...new Set(used)].filter((k) => !has(DE, k));
    expect(missing).toEqual([]);
  });

  it("jeder zusammengesetzte Schlüssel hat einen passenden Eintrag", () => {
    const dynamic = [...SRC.matchAll(/\bt\(\s*`([a-zA-Z.]+)\.\$\{/g)].map((m) => m[1]);
    expect(dynamic.length).toBeGreaterThan(5);
    for (const prefix of new Set(dynamic)) expect(Object.keys(DE).some((k) => k.startsWith(`${prefix}.`)), prefix).toBe(true);
    for (const id of ["plan", "songs", "new", "export", "sync", "tools", "settings"]) expect(DE).toHaveProperty([`nav.${id}`]);
    for (const s of ["disabled", "idle", "checking", "downloading", "ready", "waiting", "manual", "error"]) expect(DE).toHaveProperty([`update.state.${s}`]);
    for (const r of ["smoke", "source", "dev", "env", "intel", "os"]) expect(DE).toHaveProperty([`update.reason.${r}`]);
  });

  it("Platzhalter stimmen in beiden Sprachen überein", () => {
    const vars = (s: string | string[]) => [...String(s).matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort();
    for (const k of Object.keys(DE)) expect(vars(EN[k]), k).toEqual(vars(DE[k]));
  });

  it("keine Ausrufezeichen, feste englische Begriffe", () => {
    const all = (d: Record<string, string | string[]>) => Object.values(d).flat();
    for (const s of [...all(DE), ...all(EN)]) expect(s).not.toMatch(/!/);
    for (const s of all(EN)) expect(s).not.toMatch(/\b(rundown|agenda|worship order|lied)\b/i);
    expect(EN["update.title"]).toBe("Update ready");
    expect(EN["update.ready"]).toBe("Version {{version}} is downloaded. Restart to use it.");
    expect(EN["update.restart"]).toBe("Restart");
    expect(EN["update.later"]).toBe("Later");
  });

  it("Sprache aus dem System", () => {
    expect(languageFromLocale("de-AT")).toBe("de");
    expect(languageFromLocale("de")).toBe("de");
    expect(languageFromLocale("en-US")).toBe("en");
    expect(languageFromLocale("fr-FR")).toBe("en");
  });
});
