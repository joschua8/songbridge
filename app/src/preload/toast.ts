import type { SongBridgeBridge, UpdateStatus } from "../shared/types";

// Update-Hinweis nach dem Design System (docs/desktop-app/02-design.md): unten rechts, surface-3, hairline-strong,
// keine Schatten. „Neu starten“ ist in diesem Moment die eine Hauptaktion (accent). Shadow DOM, damit sich die
// Stile der Seite und des Hinweises nicht gegenseitig beeinflussen.
const CSS = `
:host { all: initial; }
.toast { position: fixed; right: 24px; bottom: 24px; z-index: 2147483647; width: 360px; box-sizing: border-box;
  padding: 16px; border-radius: 12px; background: var(--sb-surface-3); border: 1px solid var(--sb-hairline-strong);
  color: var(--sb-ink); font: 400 14px/20px Inter, system-ui, -apple-system, "Segoe UI", sans-serif; }
.toast[hidden] { display: none; }
.title { font-weight: 600; margin: 0 0 4px; }
.text { color: var(--sb-ink-muted); margin: 0 0 12px; }
.row { display: flex; gap: 8px; justify-content: flex-end; }
button { height: 40px; padding: 0 16px; border-radius: 8px; border: 1px solid transparent; cursor: pointer;
  font: 500 14px/20px Inter, system-ui, sans-serif; }
button:focus-visible { outline: 2px solid var(--sb-accent-text); outline-offset: 2px; }
.primary { background: #5e6ad2; color: #fff; }
.primary:hover { background: #4f5ac0; }
.primary:disabled { opacity: .6; cursor: default; }
.quiet { background: transparent; color: var(--sb-ink-muted); }
.quiet:hover { background: var(--sb-surface-2); color: var(--sb-ink); }
`;
const DARK = { "surface-2": "#141516", "surface-3": "#1c1d1f", "hairline-strong": "#34343a", ink: "#f7f8f8", "ink-muted": "#d0d6e0", "accent-text": "#828fff" };
const LIGHT = { "surface-2": "#eef0f2", "surface-3": "#e4e6ea", "hairline-strong": "#c8ccd2", ink: "#0f1011", "ink-muted": "#3c4149", "accent-text": "#4752b5" };

export interface ToastTexts {
  title: string;
  ready: (v: string) => string;
  waiting: string;
  restart: string;
  later: string;
}

export const TEXTS_DE: ToastTexts = {
  title: "Update bereit",
  ready: (v) => `Version ${v} ist geladen. Neu starten, um sie zu verwenden.`,
  waiting: "Eine Aktion läuft noch. SongBridge startet neu, sobald sie fertig ist.",
  restart: "Neu starten",
  later: "Später",
};

/** Zeigt den Hinweis, sobald ein Update bereitliegt; markiert „Einstellungen“ in der Seitenleiste mit einem Punkt. */
export function mountUpdateToast(doc: Document, update: SongBridgeBridge["update"], texts: ToastTexts = TEXTS_DE): (s: UpdateStatus) => void {
  const host = doc.createElement("songbridge-update");
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `<style>${CSS}</style><div class="toast" role="status" aria-live="polite" hidden>
    <p class="title"></p><p class="text"></p>
    <div class="row"><button class="quiet" data-later></button><button class="primary" data-restart></button></div></div>`;
  doc.body.appendChild(host);
  const box = root.querySelector<HTMLDivElement>(".toast")!;
  const restart = root.querySelector<HTMLButtonElement>("[data-restart]")!;
  const later = root.querySelector<HTMLButtonElement>("[data-later]")!;
  root.querySelector(".title")!.textContent = texts.title;
  restart.textContent = texts.restart;
  later.textContent = texts.later;
  let dismissedFor = "";

  const theme = () => {
    const light = doc.documentElement.dataset.theme === "light";
    Object.entries(light ? LIGHT : DARK).forEach(([k, v]) => host.style.setProperty(`--sb-${k}`, v));
  };

  const render = (s: UpdateStatus) => {
    theme();
    const pending = s.state === "ready" || s.state === "waiting";
    box.hidden = !pending || dismissedFor === s.version;
    root.querySelector(".text")!.textContent = s.state === "waiting" ? texts.waiting : texts.ready(s.version ?? "");
    restart.disabled = s.state === "waiting";
    const nav = doc.querySelector<HTMLElement>('.nav-item[data-nav="settings"]');
    if (nav) {
      let dot = nav.querySelector<HTMLElement>("[data-update-dot]");
      if (pending && !dot) {
        dot = doc.createElement("span");
        dot.dataset.updateDot = "";
        dot.setAttribute("aria-label", texts.title);
        dot.style.cssText = "display:inline-block;width:8px;height:8px;border-radius:50%;background:#5e6ad2;margin-left:auto;flex:none";
        nav.appendChild(dot);
      } else if (!pending && dot) {
        dot.remove();
      }
    }
  };

  restart.addEventListener("click", () => void update.restartNow());
  later.addEventListener("click", () => {
    dismissedFor = latest?.version ?? "";
    box.hidden = true;
    void update.later();
  });
  let latest: UpdateStatus | undefined;
  const onStatus = (s: UpdateStatus) => {
    latest = s;
    render(s);
  };
  update.onStatus(onStatus);
  void update.status().then(onStatus);
  return onStatus;
}
