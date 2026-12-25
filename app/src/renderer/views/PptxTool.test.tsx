import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import i18n from "../../i18n";
import { PptxTool } from "./ToolsView";

const { file, json, saveResponse } = vi.hoisted(() => ({ file: vi.fn(), json: vi.fn(), saveResponse: vi.fn(async () => ({ name: "Deck_propresenter.pptx", size: 1 })) }));
vi.mock("../api/hooks", async (orig) => ({ ...(await orig<object>()), useApi: () => ({ file, json }) }));
vi.mock("../api/client", async (orig) => ({ ...(await orig<object>()), saveResponse }));

const prepared = (missing: object[]) => new Response("x", { headers: { "X-Missing-Fonts": encodeURIComponent(JSON.stringify(missing)) } });
const font = (installable: boolean) => ({ name: "Kursiva", replacement: "Arial", slides: [2], installable });
const drop = () => {
  const { container } = render(<PptxTool />);
  fireEvent.change(container.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "Deck.pptx")] } });
};

describe("PowerPoint vorbereiten: erst Schriften, dann genau ein Download", () => {
  beforeEach(async () => { await i18n.changeLanguage("de"); file.mockReset(); saveResponse.mockClear(); });

  it("installiert zuerst und speichert danach einmal", async () => {
    const after = prepared([]);
    file.mockResolvedValueOnce(prepared([font(true)])).mockResolvedValueOnce(Response.json({ installed: ["Kursiva"] })).mockResolvedValueOnce(after);
    drop();
    const button = await screen.findByText("Schriften installieren und herunterladen");
    expect(saveResponse).not.toHaveBeenCalled();
    fireEvent.click(button);
    await screen.findByText(/Installiert: Kursiva/);
    expect(file.mock.calls.map((c) => c[0])).toEqual(["/api/pptx/propresenter", "/api/fonts/install", "/api/pptx/propresenter"]);
    expect(saveResponse).toHaveBeenCalledTimes(1);
    expect(saveResponse).toHaveBeenCalledWith(after, "Deck_propresenter.pptx");
  });

  it("geht auch ohne Installation, ohne die Datei neu aufzubereiten", async () => {
    const first = prepared([font(true)]);
    file.mockResolvedValueOnce(first);
    drop();
    fireEvent.click(await screen.findByText("Ohne Installation herunterladen"));
    await waitFor(() => expect(saveResponse).toHaveBeenCalledWith(first, "Deck_propresenter.pptx"));
    expect(file).toHaveBeenCalledTimes(1);
  });

  it("fehlgeschlagene Installation lässt den Weg ohne Installation offen", async () => {
    file.mockResolvedValueOnce(prepared([font(true)])).mockRejectedValueOnce(new Error("Kein Zugriff"));
    drop();
    fireEvent.click(await screen.findByText("Schriften installieren und herunterladen"));
    await screen.findByText(/Kein Zugriff/);
    fireEvent.click(screen.getByText("Ohne Installation herunterladen"));
    await waitFor(() => expect(saveResponse).toHaveBeenCalledTimes(1));
  });

  it("lädt sofort herunter, wenn sich nichts installieren lässt", async () => {
    file.mockResolvedValueOnce(prepared([font(false)]));
    drop();
    await waitFor(() => expect(saveResponse).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("Ohne Installation herunterladen")).toBeNull();
  });
});

describe("PowerPoint vorbereiten: Abweichungen anzeigen", () => {
  const slide = (n: number, findings: object[]) => ({ slide: n, original: n, split: false, diff: n, flagged: findings.length > 0, findings, before: "data:image/jpeg;base64,eA==", after: "data:image/jpeg;base64,eA==" });
  const done = () => new Response("x", { headers: { "X-Check-Id": "abc" } });
  beforeEach(async () => { await i18n.changeLanguage("de"); file.mockReset(); json.mockReset(); });

  it("zeigt erst die auffälligen Folien, auf Wunsch alle", async () => {
    file.mockResolvedValueOnce(done());
    json.mockResolvedValueOnce({ engine: "powerpoint", problem: "", fontsBefore: ["Kelpt"], general: [], slides: [slide(2, [{ text: "Text verloren: „Amen“", error: true }]), { ...slide(1, [{ text: "Schrift ersetzt", error: false }]), flagged: false }] });
    drop();
    const button = await screen.findByText("Abweichungen anzeigen");
    expect(json).not.toHaveBeenCalled();
    fireEvent.click(button);
    await screen.findByText("Text verloren: „Amen“");
    expect(json).toHaveBeenCalledWith("/api/pptx/check/abc");
    expect(screen.getByText("1 von 2 Folien ist auffällig")).toBeTruthy();
    expect(screen.getAllByRole("img")).toHaveLength(2);
    expect(screen.getByText(/Vorher-Bild.*Kelpt/)).toBeTruthy();
    expect(screen.getByText(/Bei einer Folie gibt es nur Hinweise/)).toBeTruthy();
    expect(screen.queryByText("Schrift ersetzt")).toBeNull();
    fireEvent.click(screen.getByText("Alle Folien zeigen"));
    expect(screen.getAllByRole("img")).toHaveLength(4);
  });

  it("nennt die Befunde auch ohne Programm für die Bilder", async () => {
    file.mockResolvedValueOnce(done());
    json.mockResolvedValueOnce({ engine: "", problem: "", fontsBefore: [], general: [], slides: [{ ...slide(1, [{ text: "Ein Textfeld ragt aus der Folie", error: true }]), diff: null, before: "", after: "" }] });
    drop();
    fireEvent.click(await screen.findByText("Abweichungen anzeigen"));
    await screen.findByText("Ein Textfeld ragt aus der Folie");
    expect(screen.getByText(/brauchen PowerPoint/)).toBeTruthy();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("lässt sich nach einem Fehler noch einmal versuchen", async () => {
    file.mockResolvedValueOnce(done());
    json.mockRejectedValueOnce(new Error("Keine Verbindung"));
    drop();
    fireEvent.click(await screen.findByText("Abweichungen anzeigen"));
    await screen.findByText(/Keine Verbindung/);
    expect(screen.getByText("Abweichungen anzeigen")).toBeTruthy();
  });
});
