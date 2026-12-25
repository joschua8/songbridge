import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { screen } from "@testing-library/react";
import { createRoot } from "react-dom/client";
import i18n from "../../i18n";
import type { Api } from "../api/client";
import { ApiProvider } from "../api/hooks";
import { AppStateProvider } from "../store";
import { SyncView } from "./SyncView";

const json = vi.fn();
const api = { json } as unknown as Api;

const row = (n: number) => ({ id: `s${n}`, title: `Lied ${n}`, status: "different", onlyDb: [], onlyPp: [] });
const ANSWERS: Record<string, unknown> = {
  "/api/ct/status": { loggedIn: true, user: "Erika Beispiel", url: "https://ct.example" },
  "/api/import": { running: false, log: ["Fertig"], next: 1, summary: { ok: true, downloaded: 3, skipped: 0, missing: 0, failed: [] } },
  "/api/pp/diff": { dir: "/pp", rows: [row(1), row(2), row(3)] },
};
const calls = (path: string) => json.mock.calls.filter(([url]) => (url as string).split("?")[0] === path).length;
const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

// Bewusst ohne render/fireEvent: deren act() wartet auf Ruhe und würde bei einer Endlosschleife hängen statt fehlzuschlagen.
describe("Synchronisieren: nach einem Import", () => {
  beforeEach(async () => {
    localStorage.clear();
    await i18n.changeLanguage("de");
    json.mockReset();
    json.mockImplementation(async (url: string) => { await new Promise((r) => setTimeout(r, 5)); return ANSWERS[url.split("?")[0]]; });
  });

  it("gleicht einmal mit ProPresenter ab, nicht in Endlosschleife", async () => {
    const root = createRoot(document.body.appendChild(document.createElement("div")));
    root.render(
      <ApiProvider api={api}><QueryClientProvider client={new QueryClient()}>
        <AppStateProvider initial="import"><SyncView /></AppStateProvider>
      </QueryClientProvider></ApiProvider>,
    );
    await wait(200);
    expect(calls("/api/import")).toBe(1);

    screen.getByRole("tab", { name: "Mit ProPresenter abgleichen" }).click();
    await wait(300);
    expect(screen.getAllByText("Lied 1").length).toBeGreaterThan(0);
    expect(calls("/api/pp/diff")).toBe(1);
    expect(calls("/api/import")).toBe(1);
    root.unmount();
  });
});
