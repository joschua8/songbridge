// End-to-end check of the import preview dialog (T22) in the browser UI.
//
// Not collected by pytest (it only picks up test_*.py). Run from the repository root:
//   node tests/e2e/test_import_dialog.mjs
// Needs Node with Playwright (+ Chromium) installed; starts SongBridge itself (see helpers.mjs).
// Env: PYTHON (default: python3), SCREENSHOT_DIR (optional: save a screenshot of the open dialog there).
import {existsSync, readFileSync, readdirSync, statSync} from "node:fs";
import {join, relative} from "node:path";
import assert from "node:assert/strict";
import {chromium, openView, startSongBridge, watchPage} from "./helpers.mjs";

const shots = process.env.SCREENSHOT_DIR;
const {base, data, stop} = await startSongBridge({files: {
  "app_settings.json": {ct_url: "http://127.0.0.1:9", ct_user: "technik", auto_update: false},
}});
const backupDir = join(data, "backup", "einstellungen");
const getJson = async path => (await fetch(base + path)).json();
const getStyle = async () => (await getJson("/api/export/settings")).style;
const getPlaylist = async () => (await getJson("/api/playlist/library")).settings;
const backups = () => existsSync(backupDir) ? readdirSync(backupDir).sort() : [];

// Everything in the data folder as {path: content} – to prove "nothing changed".
function snapshot(dir = data) {
  const out = {};
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) Object.assign(out, snapshot(p));
    else out[relative(data, p)] = readFileSync(p, "utf-8");
  }
  return out;
}

const RULE = {match: "Begrüßung", uuid: "6B1E8C2A-1111-4C3D-9E7F-000000000001", name: "Licht an", mode: "header"};
const exported = await (await fetch(base + "/api/config-bundle/export")).json();
const fileA = structuredClone(exported);
fileA.sections.format.title.bold = true;
fileA.sections.playlist.macro_rules = [RULE];
const MISSING = "/nicht/vorhanden/Stille-Bilder";
const fileB = structuredClone(exported);
fileB.sections.paths.silence_dir = MISSING;

let browser;
try {
  browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}, deviceScaleFactor: 1});
  // The intended 409 (changed since preview) is noted by the browser as "Failed to load resource".
  const errors = watchPage(page, {ignore: m => /Failed to load resource/.test(m.text())
    && m.location().url.endsWith("/api/config-bundle/apply")});
  const applies = [];
  page.on("request", r => { if (r.method() === "POST" && r.url().endsWith("/api/config-bundle/apply")) applies.push(r.postDataJSON()); });

  await openView(page, base, "settings");
  await page.evaluate(() => { window.noReload = true; });
  await page.locator("#s-cfg").waitFor();
  await page.waitForFunction(() => document.querySelector("#s-mrules").textContent.includes("Noch keine Regeln"));
  const dlg = page.locator("#cfg-dlg"), msg = page.locator("#s-cfg-msg");
  const importBtn = page.locator("#s-cfg-import"), applyBtn = page.locator("#cfg-dlg-apply");
  const row = s => dlg.locator(`#cfg-dlg-rows li[data-section="${s}"]`);
  const box = s => page.locator(`#cfg-sec-${s}`);
  const isOpen = () => dlg.evaluate(el => el.open);
  const choose = async (name, content) => {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), importBtn.click()]);
    await Promise.all([page.waitForFunction(() => document.querySelector("#cfg-dlg").open),
                       chooser.setFiles({name, mimeType: "application/json", buffer: Buffer.from(JSON.stringify(content))})]);
  };
  const activeId = () => page.evaluate(() => document.activeElement.id);

  // --- Dialog content (design-spec 3.2)
  const before = snapshot();
  await choose("SongBridge-Einstellungen-2026-10-04.json", fileA);
  assert.equal(await activeId(), "cfg-dlg-cancel", "initial focus on Abbrechen");
  assert.equal(await dlg.getAttribute("aria-labelledby"), "cfg-dlg-title");
  assert.equal(await dlg.getAttribute("aria-describedby"), "cfg-dlg-backup");
  assert.equal(await page.locator("#cfg-dlg-title").textContent(), "Einstellungen importieren?");
  assert.match(await page.locator("#cfg-dlg-meta").textContent(), /Datei: SongBridge-Einstellungen-2026-10-04\.json[\s\S]*Erstellt mit SongBridge .* · Format v1/);
  assert.match(await page.locator("#cfg-dlg-backup").textContent(), /Vorher wird automatisch eine Sicherung angelegt/);
  for (const s of ["format", "playlist"]) {
    assert.equal(await row(s).locator(".badge.st").textContent(), "ändert sich", s);
    assert.ok(await box(s).isChecked(), `${s} ticked by default`);
    assert.ok(await box(s).isEnabled());
  }
  for (const s of ["paths", "churchtools", "updates", "aliases"]) {
    assert.equal(await row(s).locator(".badge.st").textContent(), "gleich", s);
    assert.ok(!(await box(s).isChecked()) && await box(s).isDisabled(), `${s} not selectable`);
    assert.equal(await row(s).evaluate(el => getComputedStyle(el).opacity), "0.6");
  }
  assert.match(await row("format").locator(".sub").textContent(), /Titelfolie: Fett: wie Liedtext → an/);
  await row("playlist").locator("summary").click();
  const ruleDiff = await row("playlist").locator(".ldiff").textContent();
  assert.match(ruleDiff, /Makro-Regeln: keine → „Begrüßung“: Licht an/);
  await row("format").locator("summary").click();
  assert.ok(await row("format").locator(".ldiff").isVisible());
  assert.ok(await applyBtn.isEnabled());
  if (shots) await page.screenshot({path: join(shots, "t22-import-dialog.png")});

  // Keyboard: Tab from Abbrechen goes to Importieren; Esc cancels without changes, focus back on the import button
  await page.locator("#cfg-dlg-cancel").focus();
  await page.keyboard.press("Tab");
  assert.equal(await activeId(), "cfg-dlg-apply");
  await page.keyboard.press("Escape");
  assert.equal(await isOpen(), false, "Esc closes the dialog");
  assert.equal(await activeId(), "s-cfg-import");
  assert.deepEqual(snapshot(), before, "Esc must not change anything");
  assert.equal(applies.length, 0);

  // --- Untick a section: only the other one is applied
  await choose("SongBridge-Einstellungen-2026-10-04.json", fileA);
  await box("playlist").uncheck();
  assert.ok(await applyBtn.isEnabled());
  await box("format").uncheck();
  assert.ok(await applyBtn.isDisabled(), "nothing ticked → Importieren disabled");
  await box("format").check();
  await applyBtn.click();
  await page.waitForFunction(() => !document.querySelector("#cfg-dlg").open);
  await msg.locator(".notice.ok").waitFor();
  assert.deepEqual(applies.at(-1).sections, ["format"]);
  assert.ok(applies.at(-1).bundle && applies.at(-1).currentRev);
  const okText = await msg.locator(".notice.ok").textContent();
  assert.match(okText, /Einstellungen übernommen \(Formatierung\)\./);
  const [firstBackup] = backups();
  assert.ok(firstBackup, "backup file in DATA_DIR/backup/einstellungen (AK-1.5)");
  assert.ok(okText.includes(`backup/einstellungen/${firstBackup}`), okText);
  assert.equal((await getStyle()).title.bold, true);
  assert.deepEqual((await getPlaylist()).macro_rules, [], "unticked section stays as it was");
  // Formatting shows the new value without a page reload
  await page.evaluate(() => showTab("export"));
  await page.waitForSelector('#st-form .seg[data-k3="title.bold"]');
  assert.equal(await page.locator('#st-form .seg[data-k3="title.bold"] button[data-v="on"]').getAttribute("aria-checked"), "true");
  assert.equal(await page.evaluate(() => window.noReload), true, "no page reload");
  await page.evaluate(() => showTab("settings"));

  // --- 409: a setting changes between preview and apply
  await choose("SongBridge-Einstellungen-2026-10-04.json", fileA);
  assert.equal(await row("format").locator(".badge.st").textContent(), "gleich");
  assert.ok(await box("playlist").isChecked());
  const style = await getStyle();
  const put = await fetch(base + "/api/export/settings", {method: "PUT", headers: {"Content-Type": "application/json"},
                                                          body: JSON.stringify({...style, title_size: style.title_size + 5})});
  assert.equal(put.status, 200);
  const between = snapshot();
  await applyBtn.click();
  await page.locator("#cfg-dlg-err .notice.error").waitFor();
  assert.equal(await isOpen(), true, "dialog stays open on 409");
  assert.match(await page.locator("#cfg-dlg-err").textContent(), /seit der Vorschau geändert/);
  assert.equal(await page.locator("#cfg-dlg-err").getAttribute("role"), "alert");
  assert.deepEqual(snapshot(), between, "409 must not change anything");
  await page.locator("#cfg-dlg-recheck").click();
  await page.waitForFunction(() => !document.querySelector("#cfg-dlg-err .notice"));
  assert.equal(await row("format").locator(".badge.st").textContent(), "ändert sich", "fresh preview sees the new title size");
  assert.match(await row("format").locator(".sub").textContent(), /Titelfolie: Titelgröße/);
  assert.equal(await activeId(), "cfg-dlg-cancel");
  await box("format").uncheck();
  await applyBtn.click();
  await page.waitForFunction(() => !document.querySelector("#cfg-dlg").open);
  await msg.locator(".notice.ok").waitFor();
  assert.match(await msg.textContent(), /Einstellungen übernommen \(Playlist & Makro-Regeln\)/);
  assert.deepEqual(applies.at(-1).sections, ["playlist"]);
  assert.deepEqual((await getPlaylist()).macro_rules, [RULE]);
  assert.equal((await getStyle()).title_size, style.title_size + 5, "unticked format keeps the newer value");
  await page.waitForFunction(() => document.querySelector("#s-mrules .mr-match")?.value === "Begrüßung");
  assert.equal(backups().length, 2);

  // --- Path that does not exist here: hint with [Pfad leeren] and „Zu ProPresenter ▸“ (AK-1.8)
  await choose("SongBridge-Einstellungen-anderer-Rechner.json", fileB);
  assert.equal(await row("paths").locator(".badge.st").textContent(), "ändert sich");
  assert.match(await row("paths").locator(".sub").textContent(), /1 Pfad gibt es hier nicht/);
  await applyBtn.click();
  await page.locator("#s-cfg-paths").waitFor();
  assert.equal((await getPlaylist()).silence_dir, MISSING, "path is taken over anyway");
  const hint = await page.locator("#s-cfg-paths").textContent();
  assert.match(hint, /^\s*Hinweis: 1 Pfad gibt es auf diesem\s+Rechner nicht/);
  assert.ok(hint.includes(MISSING), hint);
  assert.equal(await page.locator("#s-silence").inputValue(), MISSING, "ProPresenter card reloaded");
  assert.equal(await page.locator("#s-silence-info .badge.missing").textContent(), "fehlt");
  await page.locator("#s-cfg-paths [data-cfg-goto]").click();
  assert.equal(await activeId(), "s-silence", "„Zu ProPresenter ▸“ focuses the field");
  await page.locator("#s-cfg-paths [data-cfg-clear]").click();
  await page.locator("#s-cfg-paths .badge.covered").waitFor();
  assert.equal((await getPlaylist()).silence_dir, "");
  assert.equal(await page.locator("#s-silence").inputValue(), "");
  assert.equal(backups().length, 3);

  assert.deepEqual(errors, [], "console errors");
  console.log("OK: import preview dialog (T22)");
} finally {
  await browser?.close();
  stop();
}
