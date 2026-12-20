import { compareVersions, isDevVersion } from "./version";

describe("compareVersions", () => {
  it("vergleicht das Schema JJJJ.MMTT.Lauf", () => {
    expect(compareVersions("2026.1227.51", "2026.1220.42")).toBeGreaterThan(0);
    expect(compareVersions("2027.103.5", "2026.1227.51")).toBeGreaterThan(0);
    expect(compareVersions("2026.1227.51", "2026.1227.51")).toBe(0);
    expect(compareVersions("v2026.1220.42", "2026.1227.1")).toBeLessThan(0);
  });
  it("Vorabversion ist älter als die fertige", () => {
    expect(compareVersions("1.0.0-dev.3", "1.0.0")).toBeLessThan(0);
  });
  it("erkennt Entwickler-Builds", () => {
    expect(isDevVersion("0.0.0-dev.12")).toBe(true);
    expect(isDevVersion("2026.1227.51")).toBe(false);
  });
});
