// End-to-end check of "Letzte Sicherungen → Wiederherstellen" (T23, ux-flows 2.4, AK-1.5) in the browser UI.
//
// Not collected by pytest (it only picks up test_*.py). Run from the repository root:
//   node tests/e2e/test_restore_ui.mjs
// Needs Node with Playwright (+ Chromium) installed; starts SongBridge itself (see helpers.mjs).
// Env: PYTHON (default: python3), SCREENSHOT_DIR (optional: save a screenshot of the backup list there).
import {existsSync, readdirSync} from "node:fs";
import {join} from "node:path";
import assert from "node:assert/strict";
import {chromium, openView, startSongBridge, watchPage} from "./helpers.mjs";

const shots = process.env.SCREENSHOT_DIR;
const {base, data, stop} = await startSongBridge({files: {
  "app_settings.json": {ct_url: "http://127.0.0.1:9", ct_user: "technik", auto_update: false},
}});
const backupDir = join(data, "backup", "einstellungen");
const backups = () => existsSync(backupDir) ? readdirSync(backupDir).sort() : [];
const getStyle = async () => (await (await fetch(base + "/api/export/settings")).json()).style;

const exported = await (await fetch(base + "/api/config-bundle/export")).json();
const original = exported.sections.format.title_size;
const fileA = structuredClone(exported);
fileA.sections.format.title_size = original + 7;

let browser;
try {
  browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}, deviceScaleFactor: 1});
  const errors = watchPage(page);
  const previews = [], applies = [];
  page.on("request", r => {
    if (r.method() !== "POST") return;
    if (/\/api\/config-bundle\/backups\/[^/]+\/preview$/.test(r.url())) previews.push(r.url());
    if (r.url().endsWith("/api/config-bundle/apply")) applies.push(r.postDataJSON());
  });

  await openView(page, base, "settings");
  await page.evaluate(() => { window.noReload = true; });
  const det = page.locator("#s-cfg-backups"), summary = det.locator("summary");
  const list = page.locator("#s-cfg-blist"), last = page.locator("#s-cfg-last");
  const dlg = page.locator("#cfg-dlg"), msg = page.locator("#s-cfg-msg");
  const activeId = () => page.evaluate(() => document.activeElement.id);
  const countIs = n => page.waitForFunction(n => document.querySelector("#s-cfg-bcount").textContent === String(n), n);

  // --- Empty state (ux-flows 2.5)
  await page.locator("#s-cfg").waitFor();
  await page.waitForResponse(r => r.url().endsWith("/api/config-bundle/backups")).catch(() => {});
  await countIs(0);
  assert.equal(await det.evaluate(el => el.tagName), "DETAILS");
  assert.equal((await summary.textContent()).trim(), "Letzte Sicherungen (0)");
  await summary.click();
  assert.equal((await list.textContent()).trim(), "Noch keine – entsteht automatisch vor jedem Import.");
  assert.ok(await last.isHidden(), "no 'Letzte automatische Sicherung' line without backups");

  // --- After an import the list shows one backup (newest first, readable date + reason)
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.locator("#s-cfg-import").click()]);
  await Promise.all([page.waitForFunction(() => document.querySelector("#cfg-dlg").open),
                     chooser.setFiles({name: "a.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(fileA))})]);
  await page.locator("#cfg-dlg-apply").click();
  await page.waitForFunction(() => !document.querySelector("#cfg-dlg").open);
  await msg.locator(".notice.ok").waitFor();
  await countIs(1);
  assert.equal((await getStyle()).title_size, original + 7);
  const [first] = backups();
  assert.match(first, /_vor-import\.json$/);
  const rows = list.locator("li[data-backup]");
  assert.equal(await rows.count(), 1);
  assert.match(await rows.first().locator(".ttl").textContent(), /^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2} · vor Import$/);
  assert.ok(await last.isVisible());
  assert.match(await last.textContent(), new RegExp(`^Letzte automatische Sicherung: \\d{2}\\.\\d{2}\\.\\d{4}, \\d{2}:\\d{2} · backup/einstellungen/${first.replace(/\./g, "\\.")}$`));
  if (shots) await page.locator("#s-cfg").screenshot({path: join(shots, "t23-backups.png")});

  // --- First click alone only arms the button (nothing requested, nothing changed)
  const btn = rows.first().locator("[data-cfg-restore]");
  assert.equal(await btn.textContent(), "Wiederherstellen");
  await btn.click();
  assert.equal(await btn.textContent(), "Wirklich wiederherstellen? Nochmal klicken");
  assert.ok(await btn.evaluate(el => el.classList.contains("armed")));
  await page.waitForTimeout(300);
  assert.equal(previews.length, 0, "first click must not request a preview");
  assert.equal(await dlg.evaluate(el => el.open), false);
  // ... and falls back after 5 s
  await page.waitForFunction(() => !document.querySelector("#s-cfg-blist [data-cfg-restore]").classList.contains("armed"), null, {timeout: 7000});
  assert.equal(await btn.textContent(), "Wiederherstellen");
  assert.equal(previews.length, 0);

  // --- Restore via keyboard: two Enter presses → dialog → Esc cancels, focus back on the button
  await btn.focus();
  await page.keyboard.press("Enter");
  assert.equal(previews.length, 0);
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector("#cfg-dlg").open);
  assert.equal(previews.length, 1);
  assert.equal(await page.locator("#cfg-dlg-title").textContent(), "Sicherung wiederherstellen?");
  assert.equal(await page.locator("#cfg-dlg-apply").textContent(), "Wiederherstellen");
  assert.ok((await page.locator("#cfg-dlg-meta").textContent()).includes(first));
  assert.equal(await activeId(), "cfg-dlg-cancel");
  await page.keyboard.press("Escape");
  assert.equal(await dlg.evaluate(el => el.open), false);
  assert.equal(await page.evaluate(() => document.activeElement.dataset.cfgRestore), first, "focus back on the restore button");
  assert.equal(applies.length, 1, "cancel does not apply");
  assert.equal(backups().length, 1);

  // --- Change a setting, restore the backup via two clicks + dialog → setting is back, list shows 2
  const style = await getStyle();
  const put = await fetch(base + "/api/export/settings", {method: "PUT", headers: {"Content-Type": "application/json"},
                                                          body: JSON.stringify({...style, title_size: original + 20})});
  assert.equal(put.status, 200);
  await btn.click();
  await btn.click();
  await page.waitForFunction(() => document.querySelector("#cfg-dlg").open);
  assert.equal(await page.locator('#cfg-dlg-rows li[data-section="format"] .badge.st').textContent(), "ändert sich");
  await page.locator("#cfg-dlg-apply").click();
  await page.waitForFunction(() => !document.querySelector("#cfg-dlg").open);
  await msg.locator(".notice.ok").waitFor();
  assert.deepEqual(applies.at(-1).backup, first);
  assert.equal((await getStyle()).title_size, original, "setting is back to the state before the import");
  await countIs(2);
  assert.equal(backups().length, 2);
  const newest = backups().find(n => n.includes("vor-wiederherstellung"));
  assert.ok(newest, "the restore made its own backup first");
  assert.equal(await rows.first().getAttribute("data-backup"), newest, "newest first");
  assert.match(await rows.first().locator(".ttl").textContent(), /· vor Wiederherstellung$/);
  assert.match(await rows.nth(1).locator(".ttl").textContent(), /· vor Import$/);
  assert.ok((await last.textContent()).includes(newest));
  assert.ok(await det.evaluate(el => el.open), "list stays open");
  assert.equal(await page.evaluate(() => document.activeElement.tagName), "SUMMARY", "focus not lost after re-render");
  // Formatting form shows the restored value without a page reload
  await page.evaluate(() => showTab("export"));
  await page.waitForFunction(v => document.querySelector('#st-form [data-k="title_size"]')?.value === String(v), original);
  assert.equal(await page.evaluate(() => window.noReload), true, "no page reload");

  assert.deepEqual(errors, [], "console errors");
  console.log("OK: restore from recent backups (T23)");
} finally {
  await browser?.close();
  stop();
}
