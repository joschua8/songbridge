// End-to-end check of the settings card "Claude (MCP)" (T31, design-spec 5, ux-flows 3.1/3.5, AK-2.1/2.4/2.7).
//
// Not collected by pytest (it only picks up test_*.py). Run from the repository root:
//   node tests/e2e/test_mcp_card.mjs
// Needs Node with Playwright (+ Chromium) installed; starts SongBridge itself (see helpers.mjs).
// Env: PYTHON (default: python3), SCREENSHOT_DIR (optional: save a screenshot of the card there).
import {join} from "node:path";
import assert from "node:assert/strict";
import {chromium, openView, startSongBridge, watchPage} from "./helpers.mjs";

const shots = process.env.SCREENSHOT_DIR;
const {base, stop} = await startSongBridge({files: {
  "app_settings.json": {ct_url: "http://127.0.0.1:9", ct_user: "technik", auto_update: false},
}});
const getStyle = async () => (await (await fetch(base + "/api/export/settings")).json()).style;
// Like the MCP server: Node fetch, no Origin, client header
const mcpPatch = async (changes, summary) => {
  const res = await fetch(base + "/api/settings/fields", {method: "PATCH",
    headers: {"Content-Type": "application/json", "X-SongBridge-Client": "mcp/test"},
    body: JSON.stringify({changes, ...(summary ? {summary} : {})})});
  const text = await res.text();
  assert.equal(res.status, 200, text);
  return JSON.parse(text).change;
};

let browser;
try {
  browser = await chromium.launch();
  const context = await browser.newContext({viewport: {width: 1440, height: 1100}, deviceScaleFactor: 1});
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {origin: base});
  const page = await context.newPage();
  // The browser notes the intended 409 of the first undo click (conflict) as a console error.
  const errors = watchPage(page, {ignore: m => /status of 409/.test(m.text()) && /\/api\/changes\/[^/]+\/undo$/.test(m.location().url || "")});
  const undos = [];
  page.on("request", r => { if (/\/api\/changes\/[^/]+\/undo$/.test(r.url())) undos.push(r.postDataJSON()); });

  const card = page.locator("#s-mcp"), list = page.locator("#s-mcp-list"), badge = page.locator("#s-mcp-status");
  const msg = page.locator("#s-mcp-msg"), setup = page.locator("#s-mcp-setup");
  const loaded = () => page.waitForFunction(() => !/Wird geladen/.test(document.querySelector("#s-mcp-list").textContent)
    && !/geprüft/.test(document.querySelector("#s-mcp-status").textContent));
  const reopenSettings = async () => {  // switching tabs reloads the card (AK-2.7)
    const resp = page.waitForResponse(r => r.url().includes("/api/changes?"));
    await page.evaluate(() => { showTab("songs"); showTab("settings"); });
    await resp;
    await loaded();
  };

  // --- Empty state, never connected, setup open, real snippets
  await openView(page, base, "settings");
  await card.waitFor();
  await loaded();
  assert.equal(await page.evaluate(() => document.querySelector(".settings").lastElementChild.id), "s-mcp", "card is last");
  assert.equal(await page.evaluate(() => document.querySelector("#s-mcp").previousElementSibling.id), "s-cfg", "after the backup card");
  assert.equal((await badge.textContent()).trim(), "○ noch nie verbunden");
  assert.ok(!(await badge.evaluate(el => el.classList.contains("covered"))));
  assert.equal((await list.textContent()).trim(), "Claude hat noch nichts geändert.");
  assert.ok(await list.locator(".empty-row").isVisible());
  assert.ok(await setup.evaluate(el => el.open), "setup is open while Claude was never used");
  const info = await (await fetch(base + "/api/mcp/info")).json();
  assert.equal(await page.locator("#s-mcp-desktop").textContent(), info.snippetDesktop);
  assert.equal(await page.locator("#s-mcp-code").textContent(), info.snippetCode);
  assert.ok(JSON.parse(info.snippetDesktop).mcpServers.songbridge.command);
  assert.match(await page.locator("#s-mcp-file").textContent(), /claude_desktop_config\.json/);
  assert.match(await card.textContent(), /Claude im Browser \(claude\.ai\) kann SongBridge nicht erreichen/);
  assert.ok(await page.locator("#s-mcp-more").isHidden());

  // --- Copy: clipboard works ...
  const copyDesk = page.locator('[data-mcp-copy="s-mcp-desktop"]');
  await copyDesk.click();
  await page.waitForFunction(() => document.querySelector('[data-mcp-copy="s-mcp-desktop"]').textContent === "Kopiert ✓");
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), info.snippetDesktop);
  // ... and falls back to selecting the text without clipboard access
  await page.evaluate(() => Object.defineProperty(navigator, "clipboard", {value: undefined, configurable: true}));
  await page.locator('[data-mcp-copy="s-mcp-code"]').click();
  await page.locator("#s-mcp-copymsg .notice.warn").waitFor();
  assert.match(await page.locator("#s-mcp-copymsg").textContent(), /Bitte mit (⌘C|Strg\+C) kopieren/);
  assert.equal(await page.evaluate(() => String(window.getSelection())), info.snippetCode);

  // --- Change via "Claude" → after reopening the tab the card lists it, status "bereit"
  const c1 = await mcpPatch([{path: "format.title.bold", value: true}]);
  assert.equal((await getStyle()).title.bold, true);
  await reopenSettings();
  assert.equal((await badge.textContent()).trim(), "● bereit");
  assert.ok(await badge.evaluate(el => el.classList.contains("covered")));
  assert.match(await page.locator("#s-mcp-seen").textContent(), /^Status: bereit – zuletzt verwendet heute \d{2}:\d{2} · 1 Änderung durch Claude\.$/);
  let row = list.locator(`li[data-change="${c1.id}"]`);
  assert.equal(await list.locator("li[data-change]").count(), 1);
  assert.match(await row.locator(".when").textContent(), /^Heute \d{2}:\d{2}$/);
  assert.equal(await row.locator(".ttl").textContent(), "Titelfolie: Fett wie Liedtext → an");
  assert.equal(await row.locator(".sub").textContent(), "Claude", "diff equal to the summary is not repeated");

  // AK-2.7: after a page reload the formatting form shows Claude's value
  await openView(page, base, "settings");
  await loaded();
  assert.ok(!(await setup.evaluate(el => el.open)), "setup closed once Claude has been used");
  const boldOn = () => page.evaluate(() => document.querySelector('#st-form .seg[data-k3="title.bold"] button[data-v="on"]').getAttribute("aria-checked"));
  assert.equal(await boldOn(), "true");
  row = list.locator(`li[data-change="${c1.id}"]`);

  // --- Undo without conflict: one click
  await row.locator("[data-mcp-undo]").click();
  await msg.locator(".notice.ok").waitFor();
  assert.equal((await msg.textContent()).trim(), "Rückgängig gemacht: Titelfolie: Fett wieder „wie Liedtext“.");
  assert.deepEqual(undos, [{}], "one click, no force");
  assert.equal((await getStyle()).title.bold, null, "value restored");
  await page.waitForFunction(id => document.querySelector(`#s-mcp-list li[data-change="${id}"]`)?.classList.contains("undone"), c1.id);
  row = list.locator(`li[data-change="${c1.id}"]`);
  assert.equal((await row.locator(".badge").textContent()).trim(), "rückgängig gemacht");
  assert.equal(await row.locator("[data-mcp-undo]").count(), 0);
  assert.equal(await page.evaluate(() => style.title.bold), null, "formatting state reloaded");
  assert.equal(await boldOn(), "false");
  // the undo itself is listed (source SongBridge) and can be undone again
  const top = list.locator("li[data-change]").first();
  assert.match(await top.locator(".ttl").textContent(), /^Rückgängig: /);
  assert.match(await top.locator(".sub").textContent(), /^SongBridge/);

  // --- Conflict: the same field changed again (PUT from the UI side) → armed, second click forces
  const before = (await getStyle()).title_size;
  const c2 = await mcpPatch([{path: "format.title_size", value: before + 4}], "Titelgröße größer");
  const st = await getStyle();
  st.title_size = before + 10;
  const put = await fetch(base + "/api/export/settings", {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(st)});
  assert.equal(put.status, 200);
  await reopenSettings();
  row = list.locator(`li[data-change="${c2.id}"]`);
  assert.equal(await row.locator(".ttl").textContent(), "Titelgröße größer");
  assert.match(await row.locator(".sub").textContent(), new RegExp(`Titelfolie: Titelgröße ${before} pt → ${before + 4} pt`));
  const ub = row.locator("[data-mcp-undo]");
  undos.length = 0;
  await ub.click();
  await page.waitForFunction(id => document.querySelector(`[data-mcp-undo="${id}"]`).classList.contains("armed"), c2.id);
  assert.equal(await ub.textContent(), "Seitdem erneut geändert – trotzdem? Nochmal klicken");
  assert.equal((await getStyle()).title_size, before + 10, "nothing changed after the first click");
  await ub.click();
  await msg.locator(".notice.ok").waitFor();
  assert.deepEqual(undos, [{}, {force: true}]);
  assert.equal((await getStyle()).title_size, before, "forced undo restores the logged value");
  await page.waitForFunction(id => document.querySelector(`#s-mcp-list li[data-change="${id}"]`)?.classList.contains("undone"), c2.id);
  assert.equal(await page.evaluate(() => style.title_size), before);

  // --- "Alle anzeigen": more than 5 entries
  for (let i = 0; i < 3; i++) await mcpPatch([{path: "format.title_meta", value: i % 2 === 0}]);
  await reopenSettings();
  const total = (await (await fetch(base + "/api/changes?limit=50")).json()).changes.length;
  assert.ok(total > 5);
  assert.equal(await list.locator("li[data-change]").count(), 5);
  assert.equal(await page.locator("#s-mcp-all").textContent(), `Alle anzeigen (${total})`);
  if (shots) await card.screenshot({path: join(shots, "t31-mcp-card.png")});
  await page.locator("#s-mcp-all").click();
  assert.equal(await list.locator("li[data-change]").count(), total);
  assert.equal(await page.locator("#s-mcp-all").textContent(), "Weniger anzeigen");
  await page.locator("#s-mcp-all").click();
  assert.equal(await list.locator("li[data-change]").count(), 5);

  assert.deepEqual(errors, [], "no console errors");
  console.log("ok – MCP card: empty state, status, setup snippets, copy + fallback, list, undo, conflict, show all");
} finally {
  if (browser) await browser.close();
  stop();
}
