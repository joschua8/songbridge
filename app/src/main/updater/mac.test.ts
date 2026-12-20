import { appBundlePath, latestRelease, pickMacUpdate, swapScript, type Release } from "./mac";

vi.mock("../log", () => ({ log: () => undefined }));

const release: Release = {
  tag_name: "v2026.1227.51", html_url: "https://github.com/x/releases/1", prerelease: false,
  assets: [
    { name: "SongBridge-2026.1227.51-mac-arm64.zip", browser_download_url: "https://dl/zip", size: 100 },
    { name: "latest-mac.yml", browser_download_url: "https://dl/yml", size: 1 },
  ],
};
const feed = { version: "2026.1227.51", files: [{ url: "SongBridge-2026.1227.51-mac-arm64.zip", sha512: "abc" }, { url: "SongBridge-2026.1227.51-mac-arm64.dmg", sha512: "x" }] };

describe("Mac-Updater", () => {
  it("wählt die ZIP, wenn die Version neuer ist", () => {
    expect(pickMacUpdate(release, feed, "2026.1220.1")).toMatchObject({ version: "2026.1227.51", url: "https://dl/zip", sha512: "abc", size: 100 });
  });
  it("nichts, wenn schon aktuell", () => {
    expect(pickMacUpdate(release, feed, "2026.1227.51")).toBeNull();
  });
  it("Fehler, wenn die ZIP im Release fehlt", () => {
    expect(() => pickMacUpdate({ ...release, assets: [] }, feed, "1")).toThrow(/fehlt/);
  });
  it("findet das .app-Bündel", () => {
    expect(appBundlePath("/Applications/SongBridge.app/Contents/MacOS/SongBridge")).toBe("/Applications/SongBridge.app");
  });
  it("Austausch-Skript wartet auf den Prozess, tauscht und öffnet neu", () => {
    const s = swapScript({ pid: 42, current: "/Applications/Song Bridge.app", next: "/tmp/new/SongBridge.app", trash: "/tmp/old.app", relaunch: true });
    expect(s).toContain("kill -0 42");
    expect(s).toContain("mv '/Applications/Song Bridge.app' '/tmp/old.app'");
    expect(s).toContain("open '/Applications/Song Bridge.app'");
    expect(swapScript({ pid: 1, current: "/a", next: "/b", trash: "/c", relaunch: false })).not.toContain("open ");
  });
  it("Vorabversionen nur auf Wunsch", async () => {
    const urls: string[] = [];
    const fetchFn = async (url: string) => {
      urls.push(url);
      return new Response(JSON.stringify(url.endsWith("latest") ? release : [{ ...release, draft: true }, { ...release, prerelease: true }]));
    };
    expect((await latestRelease(fetchFn, "o/r", false))?.prerelease).toBe(false);
    expect((await latestRelease(fetchFn, "o/r", true))?.prerelease).toBe(true);
    expect(urls[0]).toMatch(/releases\/latest$/);
  });
});
