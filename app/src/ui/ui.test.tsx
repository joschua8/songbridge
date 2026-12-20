import { act, fireEvent, render, screen } from "@testing-library/react";
import { ConfirmButton, Dialog, Segmented, StatTile, wordDiff } from ".";

describe("ConfirmButton", () => {
  it("braucht zwei Klicks und fällt nach der Zeit zurück", () => {
    vi.useFakeTimers();
    const onConfirm = vi.fn();
    render(<ConfirmButton confirm="Wirklich löschen" onConfirm={onConfirm} timeout={1000}>Löschen</ConfirmButton>);
    fireEvent.click(screen.getByText("Löschen"));
    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByText("Wirklich löschen")).toBeTruthy();
    act(() => { vi.advanceTimersByTime(1100); });
    expect(screen.getByText("Löschen")).toBeTruthy();
    fireEvent.click(screen.getByText("Löschen"));
    fireEvent.click(screen.getByText("Wirklich löschen"));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });
});

describe("Dialog", () => {
  it("schließt mit Escape und zeigt den Titel", () => {
    const onClose = vi.fn();
    render(<Dialog open title="Daten" onClose={onClose} closeLabel="Schließen"><p>Inhalt</p></Dialog>);
    expect(screen.getByRole("dialog", { name: "Daten" })).toBeTruthy();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
  it("rendert nichts, wenn geschlossen", () => {
    render(<Dialog open={false} title="Daten" onClose={() => {}} closeLabel="Schließen"><p>Inhalt</p></Dialog>);
    expect(screen.queryByText("Inhalt")).toBeNull();
  });
});

describe("wordDiff", () => {
  it("markiert nur geänderte Wörter", () => {
    const [l, r] = wordDiff("Herr ich komme zu dir", "Herr wir kommen zu dir");
    expect(l.filter((p) => p.mark).map((p) => p.text)).toEqual(["ich", "komme"]);
    expect(r.filter((p) => p.mark).map((p) => p.text)).toEqual(["wir", "kommen"]);
    expect(l.map((p) => p.text).join("")).toBe("Herr ich komme zu dir");
  });
  it("gleiche Zeilen ohne Markierung", () => {
    const [l, r] = wordDiff("Amen", "Amen");
    expect([...l, ...r].some((p) => p.mark)).toBe(false);
  });
});

describe("Segmented und StatTile", () => {
  it("Segmented meldet die Auswahl", () => {
    const onChange = vi.fn();
    render(<Segmented label="Darstellung" value="dark" onChange={onChange} items={[{ id: "dark", label: "Dunkel" }, { id: "light", label: "Hell" }]} />);
    fireEvent.click(screen.getByText("Hell"));
    expect(onChange).toHaveBeenCalledWith("light");
  });
  it("StatTile ist klickbar", () => {
    const onClick = vi.fn();
    render(<StatTile value={3} label="Neu" onClick={onClick} />);
    fireEvent.click(screen.getByText("Neu"));
    expect(onClick).toHaveBeenCalled();
  });
});
