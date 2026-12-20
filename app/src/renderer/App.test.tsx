import { fireEvent, render, screen } from "@testing-library/react";
import type { BackendStatus, SongBridgeBridge } from "../shared/types";
import i18n from "../i18n";
import { App } from "./App";

function bridge(status: BackendStatus) {
  return {
    app: { platform: "win32", locale: vi.fn(async () => "de-DE"), setLanguage: vi.fn(async () => {}), onOpenSettings: vi.fn(() => () => {}) },
    backend: { status: vi.fn(async () => status), onStatus: vi.fn(() => () => {}), restart: vi.fn(async () => {}) },
    update: {} as SongBridgeBridge["update"],
    openLogs: vi.fn(async () => {}),
  } satisfies SongBridgeBridge;
}

describe("App: Start und Fehlerseite", () => {
  beforeEach(async () => { await i18n.changeLanguage("de"); });

  it("Ladebildschirm, solange der Dienst startet", async () => {
    render(<App bridge={bridge({ state: "starting", logFile: "/l", slow: true })} />);
    expect(await screen.findByText("SongBridge wird gestartet")).toBeTruthy();
    expect(await screen.findByText("Das dauert länger als sonst.")).toBeTruthy();
  });

  it("Fehlerseite mit Neustart und Logdatei", async () => {
    const b = bridge({ state: "failed", logFile: "/data/logs/backend.log", logTail: "Traceback" });
    render(<App bridge={b} />);
    expect(await screen.findByText("Backend nicht erreichbar")).toBeTruthy();
    expect(screen.getByText("/data/logs/backend.log")).toBeTruthy();
    expect(screen.getByText("Traceback")).toBeTruthy();
    fireEvent.click(screen.getByText("Backend neu starten"));
    expect(b.backend.restart).toHaveBeenCalled();
  });

  it("Fehlerseite auf Englisch", async () => {
    await i18n.changeLanguage("en");
    render(<App bridge={bridge({ state: "failed", logFile: "/l" })} />);
    expect(await screen.findByText("Backend not reachable")).toBeTruthy();
    expect(screen.getByText("Restart backend")).toBeTruthy();
  });
});
