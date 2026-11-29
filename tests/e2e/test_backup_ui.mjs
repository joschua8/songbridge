// End-to-end check of the card "Sicherung & Wiederherstellung" (T21) in the browser UI.
//
// Not collected by pytest (it only picks up test_*.py). Run from the repository root:
//   node tests/e2e/test_backup_ui.mjs
// Needs Node with Playwright (+ Chromium) installed; starts SongBridge itself (see helpers.mjs).
// Env: PYTHON (default: python3), SCREENSHOT_DIR (optional: save a screenshot of the card there).
import {readFileSync, readdirSync, statSync} from "node:fs";
import {join, relative} from "node:path";
import assert from "node:assert/strict";
import {chromium, openView, startSongBridge, watchPage} from "./helpers.mjs";

const shots = process.env.SCREENSHOT_DIR;
const TOKEN = "e2e-geheimes-login-token";
const {base, data, stop} = await startSongBridge({files: {
  "app_settings.json": {ct_url: "http://127.0.0.1:9", ct_user: "technik", ct_token: TOKEN, auto_update: false},
}});

// Everything in the data folder (except the songs) as {path: content} – to prove "nothing changed".
function snapshot(dir = data) {
  const out = {};
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) Object.assign(out, snapshot(p));
    else out[relative(data, p)] = readFileSync(p, "utf-8");
  }
  return out;
}

let browser;
try {
  browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}, deviceScaleFactor: 1, acceptDownloads: true});
  // Rejected files are answered with 400 on purpose; the browser notes that as "Failed to load resource".
  const errors = watchPage(page, {ignore: m => /Failed to load resource/.test(m.text())
    && m.location().url.endsWith("/api/config-bundle/preview")});
  let previews = 0;
  page.on("request", r => { if (r.method() === "POST" && r.url().endsWith("/api/config-bundle/preview")) previews++; });

  await openView(page, base, "settings");
  const card = page.locator("#s-cfg");
  await card.waitFor();
  const msg = page.locator("#s-cfg-msg");
  const exportBtn = page.locator("#s-cfg-export"), importBtn = page.locator("#s-cfg-import");

  // Card is the last but one in the settings grid; texts per design spec
  // (followed only by the "Claude (MCP)" card, T31)
  assert.equal(await page.locator(".settings > .panel.card").nth(-2).getAttribute("id"), "s-cfg");
  assert.equal(await page.locator(".settings > .panel.card").last().getAttribute("id"), "s-mcp");
  assert.equal(await card.locator("h3").textContent(), "Sicherung & Wiederherstellung");
  assert.match(await card.textContent(), /Nicht enthalten:\s*Passwörter, Login-Tokens/);
  assert.equal(await msg.getAttribute("aria-live"), "polite");
  assert.equal(await page.locator("#s-cfg-file").getAttribute("accept"), ".json,application/json");
  assert.ok(await page.locator("#s-cfg-file").isHidden());

  // Export: one file SongBridge-Einstellungen-JJJJ-MM-TT.json without token (AK-1.1, AK-1.3)
  const [download] = await Promise.all([page.waitForEvent("download"), exportBtn.click()]);
  assert.match(download.suggestedFilename(), /^SongBridge-Einstellungen-\d{4}-\d{2}-\d{2}\.json$/);
  const exported = readFileSync(await download.path(), "utf-8");
  const bundle = JSON.parse(exported);
  assert.equal(bundle.kind, "songbridge-settings");
  assert.ok(!exported.includes("ct_token"), "no ct_token key in the export");
  assert.ok(!exported.includes(TOKEN), "no token value in the export");
  assert.equal(bundle.sections.churchtools.ct_user, "technik");
  await msg.locator(".notice.ok").waitFor();
  const okText = await msg.textContent();
  assert.ok(okText.includes(`Gespeichert: ${download.suggestedFilename()} heruntergeladen.`), okText);
  assert.match(okText, /Enthält: Formatierung, .*ChurchTools-Adresse und Benutzer, Auto-Update, 0 Duplikat-Zuordnungen\./);
  assert.match(okText, /Nicht enthalten:\s*Passwort, Login-Token, Lieder\./);
  assert.ok(await exportBtn.isEnabled());
  assert.equal(await exportBtn.textContent(), "Einstellungen exportieren");

  const before = snapshot();
  const choose = async (name, mimeType, buffer) => {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), importBtn.click()]);
    await chooser.setFiles({name, mimeType, buffer: Buffer.from(buffer)});
  };
  const errorShown = async re => {
    await page.waitForFunction(() => document.querySelector("#s-cfg-msg .notice.error"));
    await page.waitForFunction(() => !document.querySelector("#s-cfg-import").disabled);
    const text = await msg.textContent();
    assert.match(text, re);
    assert.match(text, /^\s*Fehler:/);
    assert.match(text, /nichts (ge|ver)ändert/);
    return text;
  };

  // Wrong type: rejected in the browser, without an upload
  previews = 0;
  await choose("Lied.pro", "application/octet-stream", "kein json");
  await errorShown(/Das ist keine Einstellungsdatei\./);
  assert.equal(previews, 0, "precheck must not upload");

  // Broken file (no JSON)
  await choose("SongBridge-Einstellungen-kaputt.json", "application/json", '{"kind": "songbridge-settings", "sec');
  await errorShown(/Die Datei lässt sich nicht lesen/);
  assert.equal(previews, 1);
  assert.equal(await page.evaluate(() => cfgImport), null);

  // Foreign JSON (e.g. export_settings.json directly)
  await choose("export_settings.json", "application/json", JSON.stringify({main: {font: "Arial"}}));
  await errorShown(/keine SongBridge-Sicherung/);

  // Invalid values: max. 5 listed, the rest as "… und N weitere"
  const bad = structuredClone(bundle);
  Object.assign(bad.sections.format, {title_size: 9000, max_lines: -3, margin_top: "viel", margin_bottom: "x",
                                      margin_left: [], margin_right: {}, title_slide: "ja"});
  await choose("SongBridge-Einstellungen-ungueltig.json", "application/json", JSON.stringify(bad));
  const invalid = await errorShown(/Die Datei enthält ungültige Werte/);
  const items = await msg.locator("li").allTextContents();
  assert.equal(items.length, 5, invalid);
  assert.ok(items.every(t => t.startsWith("Formatierung → ")), items.join(" | "));
  assert.match(invalid, /… und \d+ weitere\./);
  if (shots) await card.screenshot({path: join(shots, "t21-backup-card.png")});

  assert.deepEqual(snapshot(), before, "rejected files must not change anything");

  // Valid file: preview call, result kept for the import dialog (T22), still nothing written
  previews = 0;
  const [preview] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith("/api/config-bundle/preview")),
    choose(download.suggestedFilename(), "application/json", exported),
  ]);
  assert.equal(preview.status(), 200);
  assert.equal(previews, 1);
  // The unchanged export opens the import dialog (T22): everything "gleich", nothing to import
  await page.waitForFunction(() => document.querySelector("#cfg-dlg").open);
  assert.match(await page.locator("#cfg-dlg-notes").textContent(), /Die Datei entspricht den aktuellen Einstellungen\./);
  assert.ok(await page.locator("#cfg-dlg-apply").isDisabled());
  const kept = await page.evaluate(() => cfgImport && {name: cfgImport.name, text: cfgImport.text, rev: cfgImport.preview.currentRev,
                                                        sections: cfgImport.preview.sections.map(s => s.section ?? s.name)});
  assert.equal(kept.name, download.suggestedFilename());
  assert.equal(kept.text, exported);
  assert.ok(kept.rev, "currentRev kept for /apply");
  assert.ok(kept.sections.length > 0);
  assert.equal(await importBtn.textContent(), "Einstellungen importieren …");
  await page.locator("#cfg-dlg-cancel").click();
  assert.equal(await page.evaluate(() => document.querySelector("#cfg-dlg").open), false);
  assert.deepEqual(snapshot(), before, "a preview must not change anything");

  // Keyboard: visible accent focus ring (design spec 6.1), Tab order export -> import
  await exportBtn.focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.id), "s-cfg-import");
  const ring = await importBtn.evaluate(el => {
    const cs = getComputedStyle(el), probe = document.createElement("i");
    probe.style.color = "var(--accent)"; document.body.append(probe);
    const accent = getComputedStyle(probe).color; probe.remove();
    return {visible: el.matches(":focus-visible"), style: cs.outlineStyle, width: cs.outlineWidth, color: cs.outlineColor, accent,
            offset: cs.outlineOffset};
  });
  assert.ok(ring.visible, "focus-visible after keyboard navigation");
  assert.deepEqual([ring.style, ring.width, ring.offset, ring.color], ["solid", "2px", "2px", ring.accent]);
  // Enter triggers the import button, which opens the (hidden) file input
  await page.evaluate(() => document.querySelector("#s-cfg-file").addEventListener("click", e => { window.cfgPicked = true; e.preventDefault(); }, {once: true}));
  await page.keyboard.press("Enter");
  assert.equal(await page.evaluate(() => window.cfgPicked), true);

  // .seg buttons: hover rule present, ring drawn inside (the group clips with overflow: hidden)
  await page.evaluate(() => showTab("export"));
  const segBtn = page.locator('#st-form .seg[data-k3="title.bold"] button[data-v="on"]');
  await segBtn.waitFor();
  await segBtn.hover();
  const hover = await segBtn.evaluate(el => getComputedStyle(el).backgroundColor);
  assert.notEqual(hover, "rgba(0, 0, 0, 0)", "hover background on .seg button");

  assert.deepEqual(errors, [], "console errors");
  console.log("OK: backup and restore card (T21)");
} finally {
  await browser?.close();
  stop();
}
