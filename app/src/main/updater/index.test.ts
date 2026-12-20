import type { UpdateStatus } from "../../shared/types";
import { UpdateController, type PlatformUpdater } from "./index";

vi.mock("../log", () => ({ log: () => undefined }));

function impl(result: Partial<UpdateStatus> | Error | null): PlatformUpdater & { installs: boolean[] } {
  const installs: boolean[] = [];
  return {
    installs,
    async check(report) {
      if (result instanceof Error) throw result;
      if (result) report(result);
    },
    install: (relaunch) => installs.push(relaunch),
    installOnQuit: () => installs.push(false),
  };
}

const hooks = (busy: boolean[] = []) => ({ autoEnabled: async () => true, busy: async () => busy.shift() ?? false });

describe("UpdateController", () => {
  it("ohne Plattform-Updater: abgeschaltet mit Grund", async () => {
    const c = new UpdateController("0.0.0-dev.1", null, hooks(), "Entwickler-Build");
    await c.check();
    expect(c.status).toMatchObject({ state: "disabled", reason: "Entwickler-Build" });
  });

  it("kein Update: idle mit Zeitpunkt", async () => {
    const c = new UpdateController("2026.1220.1", impl(null), hooks());
    await c.check();
    expect(c.status.state).toBe("idle");
    expect(c.status.checkedAt).toBeGreaterThan(0);
  });

  it("geladenes Update: ready; „Neu starten“ installiert mit Neustart", async () => {
    const p = impl({ state: "ready", version: "2026.1227.2" });
    const c = new UpdateController("2026.1220.1", p, hooks());
    await c.check();
    expect(c.status).toMatchObject({ state: "ready", version: "2026.1227.2" });
    await c.restartNow();
    expect(p.installs).toEqual([true]);
  });

  it("„Neu starten“ wartet, solange das Backend beschäftigt ist", async () => {
    vi.useFakeTimers();
    const p = impl({ state: "ready", version: "2" });
    const c = new UpdateController("1", p, hooks([true, false]));
    await c.check();
    const done = c.restartNow();
    await vi.advanceTimersByTimeAsync(0);
    expect(c.status.state).toBe("waiting");
    expect(p.installs).toEqual([]);
    await vi.advanceTimersByTimeAsync(2000);
    await done;
    expect(p.installs).toEqual([true]);
    vi.useRealTimers();
  });

  it("„Später“: beim Beenden still installieren", async () => {
    const p = impl({ state: "ready", version: "2" });
    const c = new UpdateController("1", p, hooks());
    await c.check();
    c.onQuit();
    expect(p.installs).toEqual([false]);
  });

  it("Fehler landen im Status, nicht als Absturz", async () => {
    const c = new UpdateController("1", impl(new Error("offline")), hooks());
    await c.check();
    expect(c.status).toMatchObject({ state: "error", error: "offline" });
  });

  it("schedule sucht nur, wenn automatische Updates an sind", async () => {
    vi.useFakeTimers();
    const p = impl(null);
    const check = vi.spyOn(p, "check");
    const c = new UpdateController("1", p, { autoEnabled: async () => false, busy: async () => false });
    c.schedule(10, 100);
    await vi.advanceTimersByTimeAsync(250);
    expect(check).not.toHaveBeenCalled();
    expect(c.status.auto).toBe(false);
    c.stop();
    vi.useRealTimers();
  });
});
