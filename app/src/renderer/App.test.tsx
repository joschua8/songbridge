import { fireEvent, render, screen } from "@testing-library/react";
import type { BackendStatus, SongBridgeBridge } from "../shared/types";
import { App } from "./App";

function bridge(status: BackendStatus) {
  return {
    app: { platform: "win32" },
    backend: { status: vi.fn(async () => status), onStatus: vi.fn(() => () => {}), restart: vi.fn(async () => {}) },
    update: {} as SongBridgeBridge["update"],
    openLogs: vi.fn(async () => {}),
  } satisfies SongBridgeBridge;
}

describe("App (Stufe 1)", () => {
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
});
