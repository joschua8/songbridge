import { EventEmitter } from "node:events";
import type { UpdateDisabledReason, UpdateStatus } from "../../shared/types";
import { log } from "../log";

export const CHECK_INTERVAL_MS = 6 * 3600 * 1000;
export const FIRST_CHECK_DELAY_MS = 30 * 1000;
const BUSY_POLL_MS = 2000;

/** Plattform-Teil: sucht, lädt und installiert. Meldet Fortschritt über `report`. */
export interface PlatformUpdater {
  check(report: (patch: Partial<UpdateStatus>) => void): Promise<void>;
  /** Installiert das geladene Update. relaunch: danach neu starten (sonst nur beim Beenden einspielen). */
  install(relaunch: boolean): void;
  /** Wird beim Beenden aufgerufen, wenn ein Update bereitliegt. */
  installOnQuit(): void;
}

export interface UpdateHooks {
  /** Automatische Updates eingeschaltet? (Einstellung im Backend) */
  autoEnabled(): Promise<boolean>;
  /** Läuft gerade eine längere Aktion im Backend? Dann wartet „Neu starten“. */
  busy(): Promise<boolean>;
}

/**
 * Hintergrund-Updates: kurz nach dem Start und danach alle 6 Stunden suchen, im Hintergrund laden,
 * dann „ready“ melden (Hinweis „Update bereit“). „Neu starten“ installiert sofort, sonst beim Beenden.
 */
export class UpdateController extends EventEmitter {
  status: UpdateStatus;
  private timer?: NodeJS.Timeout;
  private running?: Promise<void>;

  constructor(
    current: string,
    private readonly impl: PlatformUpdater | null,
    private readonly hooks: UpdateHooks,
    disabledReason?: UpdateDisabledReason,
  ) {
    super();
    this.status = impl
      ? { state: "idle", current, auto: true }
      : { state: "disabled", current, auto: false, reason: disabledReason };
  }

  /** Planmäßige Suche starten (nur wenn Updates möglich und eingeschaltet sind). */
  schedule(firstDelay = FIRST_CHECK_DELAY_MS, interval = CHECK_INTERVAL_MS): void {
    if (!this.impl) return;
    const tick = async () => {
      const auto = await this.hooks.autoEnabled().catch(() => true);
      this.set({ auto });
      if (auto) await this.check();
      this.timer = setTimeout(tick, interval);
    };
    this.timer = setTimeout(tick, firstDelay);
  }

  /** Einstellung „automatisch aktualisieren“ geändert: gilt ab der nächsten planmäßigen Suche. */
  setAuto(on: boolean): void {
    if (this.impl) this.set({ auto: on });
  }

  stop(): void {
    clearTimeout(this.timer);
  }

  /** Suchen (und laden). Läuft schon eine Suche, wird auf sie gewartet. Ist ein Update fertig, passiert nichts. */
  check(): Promise<void> {
    if (!this.impl || ["ready", "waiting", "manual"].includes(this.status.state)) return Promise.resolve();
    if (this.running) return this.running;
    this.set({ state: "checking", error: undefined });
    this.running = this.impl
      .check((patch) => this.set(patch))
      .catch((err: unknown) => {
        log("Update fehlgeschlagen:", err);
        this.set({ state: "error", error: err instanceof Error ? err.message : String(err) });
      })
      .finally(() => {
        this.running = undefined;
        if (this.status.state === "checking") this.set({ state: "idle" });
        this.set({ checkedAt: Date.now() });
      });
    return this.running;
  }

  /** „Neu starten“: wartet, bis keine längere Aktion mehr läuft, dann installieren und neu starten. */
  async restartNow(): Promise<void> {
    if (!this.impl || !["ready", "waiting"].includes(this.status.state)) return;
    this.set({ state: "waiting" });
    while (await this.hooks.busy().catch(() => false)) {
      await new Promise((r) => setTimeout(r, BUSY_POLL_MS));
    }
    log(`Installiere Version ${this.status.version} und starte neu.`);
    this.impl.install(true);
  }

  /** Beim Beenden: ein bereitliegendes Update still einspielen (Q12). */
  onQuit(): void {
    if (this.impl && ["ready", "waiting"].includes(this.status.state)) {
      log(`Installiere Version ${this.status.version} beim Beenden.`);
      this.impl.installOnQuit();
    }
  }

  set(patch: Partial<UpdateStatus>): void {
    this.status = { ...this.status, ...patch };
    this.emit("status", this.status);
  }
}
