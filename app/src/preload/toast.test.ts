import type { UpdateStatus } from "../shared/types";
import { mountUpdateToast } from "./toast";

function setup() {
  document.body.innerHTML = `<nav><button class="nav-item" data-nav="settings">Einstellungen</button></nav>`;
  const update = { status: vi.fn(async () => ({ state: "idle", current: "1", auto: true }) as UpdateStatus), onStatus: vi.fn(() => () => {}),
    check: vi.fn(), restartNow: vi.fn(async () => {}), later: vi.fn(async () => {}) };
  const push = mountUpdateToast(document, update);
  const root = document.querySelector("songbridge-update")!.shadowRoot!;
  return { update, push, box: root.querySelector<HTMLElement>(".toast")!, root };
}

describe("Update-Hinweis", () => {
  it("erscheint bei „ready“ mit Version, Punkt an Einstellungen", () => {
    const { push, box } = setup();
    expect(box.hidden).toBe(true);
    push({ state: "ready", current: "1", version: "2026.1227.51", auto: true });
    expect(box.hidden).toBe(false);
    expect(box.textContent).toContain("Version 2026.1227.51 ist geladen");
    expect(document.querySelector("[data-update-dot]")).not.toBeNull();
  });
  it("„Neu starten“ und „Später“", () => {
    const { push, box, root, update } = setup();
    push({ state: "ready", current: "1", version: "2", auto: true });
    root.querySelector<HTMLButtonElement>("[data-restart]")!.click();
    expect(update.restartNow).toHaveBeenCalled();
    root.querySelector<HTMLButtonElement>("[data-later]")!.click();
    expect(box.hidden).toBe(true);
    push({ state: "ready", current: "1", version: "2", auto: true });
    expect(box.hidden).toBe(true); // bleibt weg, der Punkt bleibt
    expect(document.querySelector("[data-update-dot]")).not.toBeNull();
  });
  it("wartet auf laufende Aktion", () => {
    const { push, root } = setup();
    push({ state: "waiting", current: "1", version: "2", auto: true });
    expect(root.textContent).toContain("Eine Aktion läuft noch");
    expect(root.querySelector<HTMLButtonElement>("[data-restart]")!.disabled).toBe(true);
  });
});
