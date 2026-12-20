import { mkdtempSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { dataDir } from "./paths";

describe("dataDir", () => {
  it("nimmt SONGBRIDGE_DATA", () => {
    expect(dataDir({ SONGBRIDGE_DATA: "/x/y" }, "/home/a")).toBe("/x/y");
  });
  it("nimmt einen vorhandenen Ordner mit früherem Namen", () => {
    const home = mkdtempSync(join(tmpdir(), "sb-"));
    mkdirSync(join(home, "Liedbruecke"));
    expect(dataDir({}, home)).toBe(join(home, "Liedbruecke"));
  });
  it("sonst ~/SongBridge", () => {
    const home = mkdtempSync(join(tmpdir(), "sb-"));
    expect(dataDir({}, home)).toBe(join(home, "SongBridge"));
  });
});
