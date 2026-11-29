// End-to-end check of the "Titelfolie" fieldset (T24) in the browser UI.
//
// Not collected by pytest (it only picks up test_*.py). Run from the repository root:
//   node tests/e2e/test_title_ui.mjs
// Needs Node with Playwright (+ Chromium) installed. The script starts SongBridge itself on a free port
// with a temporary data folder containing one fixture song, and stops it at the end.
// Env: PYTHON (default: python3), SCREENSHOT_DIR (optional: save screenshots there).
import {spawn} from "node:child_process";
import {mkdtempSync, mkdirSync, copyFileSync, rmSync} from "node:fs";
import {createRequire} from "node:module";
import {createServer} from "node:net";
import {tmpdir} from "node:os";
import {join, dirname} from "node:path";
import {fileURLToPath} from "node:url";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const {chromium} = require("playwright");

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const shots = process.env.SCREENSHOT_DIR;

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

const data = mkdtempSync(join(tmpdir(), "sb-e2e-"));
mkdirSync(join(data, "songs"));
copyFileSync(join(ROOT, "tests/fixtures/sng/einsprachig.sng"), join(data, "songs/einsprachig.sng"));
const port = await freePort(), base = `http://127.0.0.1:${port}`;
const server = spawn(process.env.PYTHON || "python3", ["-m", "songbridge", "--no-browser", "--port", String(port)], {
  cwd: ROOT, env: {...process.env, SONGBRIDGE_DATA: data, SONGBRIDGE_NO_UPDATE: "1"}, stdio: ["ignore", "ignore", "inherit"],
});

const getTitle = async () => (await (await fetch(base + "/api/export/settings")).json()).style.title;
let browser;
try {
  await waitUp(base, server);
  browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}, deviceScaleFactor: 1});
  const errors = [];
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", e => errors.push(String(e)));
  page.on("response", r => { if (r.status() >= 400) console.log("HTTP", r.status(), r.request().method(), r.url()); });
  let puts = 0;
  page.on("request", r => { if (r.method() === "PUT" && r.url().endsWith("/api/export/settings")) puts++; });

  await page.goto(base + "/");
  // Directly to "Export & Formatierung" (the ProPresenter area would first open "Abgleich", which
  // answers 400 without a configured ProPresenter library).
  await page.waitForFunction(() => typeof showTab === "function");
  await page.evaluate(() => showTab("export"));
  await page.waitForSelector('#st-form .seg[data-k3="title.bold"]');
  await page.waitForSelector("#pv-slides .stage[data-title] .p");

  const row = key => page.locator(`#st-form [data-row="${key}"]`);
  const bold = page.locator('#st-form .seg[data-k3="title.bold"]');
  const radio = (seg, v) => seg.locator(`button[data-v="${v}"]`);
  const savedOk = () => page.waitForFunction(() => document.querySelector("#st-saved").textContent.includes("Gespeichert"));

  // Default: everything "wie Liedtext", no accent dots
  assert.deepEqual(await getTitle(), {font: null, color: null, bold: null, italic: null, uppercase: null});
  assert.equal(await radio(bold, "inherit").getAttribute("aria-checked"), "true");
  assert.equal(await page.locator("#st-form .st-row.own").count(), 0);
  assert.equal(await bold.getAttribute("role"), "radiogroup");

  // Song text not bold (the example default is bold), so a bold title is visibly different
  await page.click('#st-form .toggles button[data-k="main.bold"]');
  await savedOk();
  assert.equal(await radio(bold, "inherit").getAttribute("title"), "Liedtext: nicht fett");
  await page.waitForFunction(() => getComputedStyle(document.querySelector("#pv-slides .stage[data-title] .p")).fontWeight === "400");

  // Title bold "An" -> PUT, saved as true, preview tile bold
  puts = 0;
  await radio(bold, "on").click();
  await savedOk();
  assert.ok(puts >= 1, "expected a PUT /api/export/settings");
  assert.equal((await getTitle()).bold, true);
  assert.equal(await radio(bold, "on").getAttribute("aria-checked"), "true");
  assert.ok(await row("title.bold").evaluate(el => el.classList.contains("own")), "accent dot on own value");
  await page.waitForFunction(() => getComputedStyle(document.querySelector("#pv-slides .stage[data-title] .p")).fontWeight === "700");
  const lyricWeight = await page.locator("#pv-slides .stage:not([data-title]) .p").first().evaluate(el => getComputedStyle(el).fontWeight);
  assert.equal(lyricWeight, "400", "song text stays not bold");

  // Keyboard: arrows move within the 3-way control
  await radio(bold, "on").focus();
  await page.keyboard.press("ArrowRight");
  assert.equal(await radio(bold, "off").getAttribute("aria-checked"), "true");
  assert.equal(await page.evaluate(() => document.activeElement.dataset.v), "off");
  await page.keyboard.press("ArrowRight");  // wraps to "Liedtext"
  assert.equal(await radio(bold, "inherit").getAttribute("aria-checked"), "true");
  await page.keyboard.press("ArrowLeft");
  assert.equal(await radio(bold, "off").getAttribute("aria-checked"), "true");
  await savedOk();
  assert.equal((await getTitle()).bold, false);

  // Own font, colour, italic
  await page.selectOption('#st-form select[data-k="title.font"]', "Arial");
  await page.uncheck('#st-form [data-inherit="title.color"]');
  assert.ok(await page.locator('#st-form [data-own="title.color"]').isEnabled());
  await radio(page.locator('#st-form .seg[data-k3="title.italic"]'), "on").click();
  await page.waitForTimeout(700);
  await savedOk();
  let t = await getTitle();
  assert.equal(t.font, "Arial");
  assert.match(t.color, /^#[0-9a-f]{6}$/);
  assert.equal(t.italic, true);
  await page.waitForFunction(() => getComputedStyle(document.querySelector("#pv-slides .stage[data-title] .p")).fontStyle === "italic");
  if (shots) await page.locator(".style-pane").screenshot({path: join(shots, "t24-title-own.png")});

  // "Titelfolie wieder wie Liedtext" -> all null
  await page.click("#st-title-inherit");
  await page.waitForTimeout(700);
  await savedOk();
  assert.deepEqual(await getTitle(), {font: null, color: null, bold: null, italic: null, uppercase: null});
  assert.equal(await page.locator("#st-form .st-row.own").count(), 0);
  assert.ok(await page.locator('#st-form [data-own="title.color"]').isDisabled());

  // Value rejected by the server (unknown font comes back as null): red row plus error text
  await page.evaluate(() => { style.title.font = "Gibt es nicht"; styleChanged(); });
  await savedOk();
  assert.ok(await row("title.font").evaluate(el => el.classList.contains("err")));
  assert.match(await page.locator('#st-form [data-err="title.font"]').textContent(), /^Fehler: Schriftart nicht gefunden/);
  assert.equal((await getTitle()).font, null);
  await page.selectOption('#st-form select[data-k="title.font"]', "");
  await savedOk();
  assert.ok(await page.locator('#st-form [data-err="title.font"]').isHidden());

  // "Auf Beispiel zurücksetzen" also resets the title fields
  await radio(page.locator('#st-form .seg[data-k3="title.uppercase"]'), "on").click();
  await page.waitForTimeout(700);
  await savedOk();
  assert.equal((await getTitle()).uppercase, true);
  await page.click("#st-reset");
  await page.waitForTimeout(700);
  await savedOk();
  assert.equal((await getTitle()).uppercase, null);

  // Title slide off -> title rows disabled
  await page.uncheck('#st-form [data-k="title_slide"]');
  for (const v of ["inherit", "on", "off"]) assert.ok(await radio(bold, v).isDisabled());
  assert.ok(await page.locator('#st-form select[data-k="title.font"]').isDisabled());
  assert.ok(await page.locator('#st-form [data-inherit="title.color"]').isDisabled());
  assert.ok(await page.locator('#st-form [data-k="title_size"]').isDisabled());
  assert.ok(await page.locator("#st-title-inherit").isDisabled());
  assert.equal(await row("title.bold").evaluate(el => el.style.opacity), "0.5");
  assert.ok(await page.locator('#st-form [data-k="title_slide"]').isEnabled());
  await page.waitForTimeout(700);
  await savedOk();
  if (shots) await page.locator(".style-pane").screenshot({path: join(shots, "t24-title-off.png")});
  await page.check('#st-form [data-k="title_slide"]');
  assert.ok(await radio(bold, "on").isEnabled());
  await page.waitForTimeout(700);
  await savedOk();

  assert.deepEqual(errors, [], "console errors");
  console.log("OK: title slide UI (T24)");
} finally {
  await browser?.close();
  server.kill();
  rmSync(data, {recursive: true, force: true});
}
