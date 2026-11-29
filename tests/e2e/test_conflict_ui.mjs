// End-to-end check that the UI does not overwrite changes Claude made (T32, ux-flows 3.3 / W1, AK-2.7).
//
// Not collected by pytest (it only picks up test_*.py). Run from the repository root:
//   node tests/e2e/test_conflict_ui.mjs
// Needs Node with Playwright (+ Chromium) installed; starts SongBridge itself (see helpers.mjs).
// Env: PYTHON (default: python3), SCREENSHOT_DIR (optional: save a screenshot of the notice there).
import {join} from "node:path";
import assert from "node:assert/strict";
import {chromium, openView, startSongBridge, watchPage} from "./helpers.mjs";

const shots = process.env.SCREENSHOT_DIR;
const {base, stop} = await startSongBridge({files: {
  "app_settings.json": {ct_url: "http://127.0.0.1:9", ct_user: "technik", auto_update: false},
}});
const getStyle = async () => (await (await fetch(base + "/api/export/settings")).json()).style;
const getPl = async () => (await (await fetch(base + "/api/playlist/library")).json()).settings;
// Like the MCP server: Node fetch, no Origin, client header
const mcpPatch = async (changes, summary) => {
  const res = await fetch(base + "/api/settings/fields", {method: "PATCH",
    headers: {"Content-Type": "application/json", "X-SongBridge-Client": "mcp/test"},
    body: JSON.stringify({changes, ...(summary ? {summary} : {})})});
  const text = await res.text();
  assert.equal(res.status, 200, text);
  return JSON.parse(text).change;
};
const sleep = ms => new Promise(r => setTimeout(r, ms));

let browser;
try {
  browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}, deviceScaleFactor: 1});
  // The browser notes the intended 409 answers of the stale saves as console errors.
  const errors = watchPage(page, {ignore: m => /status of 409/.test(m.text())
    && /\/api\/(export|playlist)\/settings$/.test(m.location().url || "")});
  const puts = {format: [], playlist: []};
  page.on("request", r => {
    if (r.method() !== "PUT") return;
    if (r.url().endsWith("/api/export/settings")) puts.format.push(r.postDataJSON());
    if (r.url().endsWith("/api/playlist/settings")) puts.playlist.push(r.postDataJSON());
  });

  await openView(page, base, "export");
  await page.waitForSelector('#st-form .seg[data-k3="title.bold"]');
  const bold = page.locator('#st-form .seg[data-k3="title.bold"]');
  const italic = page.locator('#st-form .seg[data-k3="title.italic"]');
  const lines = page.locator('#st-form [data-k="lines_per_slide"]');
  const notice = page.locator("#st-conflict .notice");
  const saved = page.locator("#st-saved");
  const savedOk = () => page.waitForFunction(() => document.querySelector("#st-saved").textContent.includes("Gespeichert"));
  const focusWindow = () => page.evaluate(() => window.dispatchEvent(new Event("focus")));

  // --- Own edits save as before, now with baseRev
  await lines.fill("3");
  await savedOk();
  assert.equal((await getStyle()).lines_per_slide, 3);
  assert.equal(typeof puts.format.at(-1).baseRev, "string", "PUT carries baseRev");
  assert.equal(await notice.count(), 0);

  // --- Claude makes the title bold while the tab is open; the next UI edit gets 409
  await mcpPatch([{path: "format.title.bold", value: true}], "Titelfolie: Fett: wie Liedtext → an");
  puts.format.length = 0;
  await lines.fill("4");
  await notice.waitFor();
  assert.equal(puts.format.length, 1, "exactly the one stale PUT");
  const text = await notice.textContent();
  assert.match(text, /^Hinweis: Claude hat die Formatierung geändert \(Titelfolie: Fett: wie Liedtext → an, \d\d:\d\d\)/);
  assert.match(text, /nicht gespeichert/);
  assert.ok(await page.locator("#st-reload").isVisible());
  assert.equal(await saved.textContent(), "Nicht gespeichert");
  let st = await getStyle();
  assert.equal(st.title.bold, true, "Claude's value is still stored");
  assert.equal(st.lines_per_slide, 3, "the stale edit was not stored");
  if (shots) await page.locator(".style-pane").screenshot({path: join(shots, "conflict-format.png")});

  // Autosave is paused: further edits do not PUT, the notice stays
  await lines.fill("5");
  await radio(italic, "on").click();
  await sleep(1000);
  assert.equal(puts.format.length, 1, "no PUT while paused");
  assert.ok(await notice.isVisible());
  assert.equal((await getStyle()).title.italic, null);

  // [Neu laden] → form shows Claude's value, the next edit saves fine
  await page.click("#st-reload");
  await page.waitForFunction(() => !document.querySelector("#st-conflict").innerHTML);
  assert.equal(await radio(bold, "on").getAttribute("aria-checked"), "true");
  assert.equal(await lines.inputValue(), "3");
  assert.match(await saved.textContent(), /^Zuletzt geändert über Claude, \d\d:\d\d$/);
  await lines.fill("6");
  await savedOk();
  st = await getStyle();
  assert.equal(st.lines_per_slide, 6);
  assert.equal(st.title.bold, true, "Claude's change survives the next save");

  // --- Focus path without unsaved edits: silent reload + small info
  await mcpPatch([{path: "format.title.italic", value: true}]);
  await focusWindow();
  await page.waitForFunction(() => document.querySelector("#st-saved").textContent.startsWith("Zuletzt geändert über Claude"));
  assert.equal(await notice.count(), 0, "no notice when nothing was unsaved");
  assert.equal(await radio(italic, "on").getAttribute("aria-checked"), "true");
  await lines.fill("2");
  await savedOk();
  assert.equal((await getStyle()).title.italic, true);

  // --- Focus path with an unsaved edit: the same notice, nothing overwritten
  await mcpPatch([{path: "format.title.uppercase", value: true}]);
  puts.format.length = 0;
  await page.evaluate(() => {
    const el = document.querySelector('#st-form [data-k="lines_per_slide"]');
    el.value = "7"; el.dispatchEvent(new Event("input", {bubbles: true}));
    window.dispatchEvent(new Event("focus"));
  });
  await notice.waitFor();
  await sleep(800);
  assert.match(await notice.textContent(), /^Hinweis: Claude hat die Formatierung geändert/);
  st = await getStyle();
  assert.equal(st.title.uppercase, true);
  assert.equal(st.lines_per_slide, 2);
  assert.ok(puts.format.length <= 1, "at most the one stale PUT (if the timer won the race)");
  await page.click("#st-reload");
  await page.waitForFunction(() => !document.querySelector("#st-conflict").innerHTML);
  assert.equal(await lines.inputValue(), "2");

  // --- Playlist settings: same 409 path
  await openView(page, base, "settings");
  const macros = page.locator('#tab-settings [data-pl="macros_enabled"]');  // styled checkbox: click its label
  const macrosLabel = page.locator('#tab-settings label:has([data-pl="macros_enabled"])');
  await macrosLabel.waitFor();
  await page.waitForFunction(() => !!plSettings);
  const before = await getPl();
  await macrosLabel.click();  // own change saves with baseRev
  await page.waitForFunction(() => document.querySelector("#pl-saved").textContent === "gespeichert");
  assert.equal((await getPl()).macros_enabled, !before.macros_enabled);
  assert.equal(typeof puts.playlist.at(-1).baseRev, "string");

  await mcpPatch([{path: "playlist.include_items", value: !before.include_items}], "Auch normale Ablaufpunkte: an");
  puts.playlist.length = 0;
  await macrosLabel.click();
  const plNotice = page.locator("#s-pl-conflict .notice");
  await plNotice.waitFor();
  assert.match(await plNotice.textContent(), /^Hinweis: Claude hat die Playlist-Einstellungen geändert \(Auch normale Ablaufpunkte: an, \d\d:\d\d\)/);
  assert.match(await plNotice.textContent(), /nicht gespeichert/);
  let pl = await getPl();
  assert.equal(pl.include_items, !before.include_items, "Claude's value is still stored");
  assert.equal(pl.macros_enabled, !before.macros_enabled, "the stale edit was not stored");
  assert.equal(await macros.isChecked(), before.macros_enabled, "the unsaved edit stays visible");
  await macrosLabel.click();  // paused: no PUT
  await sleep(500);
  assert.equal(puts.playlist.length, 1);
  if (shots) await page.screenshot({path: join(shots, "conflict-playlist.png")});

  await page.locator("#s-pl-conflict [data-pl-reload]").click();
  await page.waitForFunction(() => !document.querySelector("#s-pl-conflict").innerHTML);
  assert.equal(await page.evaluate(() => plSettings.include_items), !before.include_items);
  assert.equal(await macros.isChecked(), !before.macros_enabled);
  assert.match(await page.locator("#pl-saved").textContent(), /^Zuletzt geändert über Claude/);
  await macrosLabel.click();
  await page.waitForFunction(() => document.querySelector("#pl-saved").textContent === "gespeichert");
  pl = await getPl();
  assert.equal(pl.macros_enabled, before.macros_enabled);
  assert.equal(pl.include_items, !before.include_items);

  // Playlist focus path without unsaved edits: silent reload
  await mcpPatch([{path: "playlist.fuzzy", value: !pl.fuzzy}]);
  await focusWindow();
  await page.waitForFunction(() => document.querySelector("#pl-saved").textContent.startsWith("Zuletzt geändert über Claude"));
  assert.equal(await page.evaluate(() => plSettings.fuzzy), !pl.fuzzy);
  assert.equal(await page.locator(".pl-conflict .notice").count(), 0);

  // Fresh page load: "Zuletzt geändert über Claude" while Claude's last formatting change still holds
  await mcpPatch([{path: "format.title.bold", value: false}]);
  await openView(page, base, "export");
  await page.waitForFunction(() => document.querySelector("#st-saved").textContent.startsWith("Zuletzt geändert über Claude"));

  assert.deepEqual(errors, [], "no console errors");
  console.log("ok – conflict UI");
} finally {
  await browser?.close();
  stop();
}

function radio(seg, v) { return seg.locator(`button[data-v="${v}"]`); }
