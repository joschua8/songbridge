// electron-builder-Hook (afterPack): signiert das ganze .app-Bündel ad hoc, bevor DMG und ZIP daraus entstehen.
//
// electron-builder 25 sucht zu `identity: "-"` ein Zertifikat im Schlüsselbund, findet keins und überspringt das
// Signieren ohne Fehler. Dann trägt nur das Programm selbst die Signatur des Linkers, Contents/_CodeSignature fehlt,
// und der Mac-Updater (src/main/updater/mac.ts) lehnt die neue Version bei `codesign --verify` ab.
import { execFileSync } from "node:child_process";
import { join } from "node:path";

export default async function signMac(context) {
  if (context.electronPlatformName !== "darwin") return;
  const app = join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`);
  execFileSync("/usr/bin/codesign", ["--force", "--deep", "--sign", "-", app], { stdio: "inherit" });
  execFileSync("/usr/bin/codesign", ["--verify", "--deep", app], { stdio: "inherit" });
}
