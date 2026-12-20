// Main-Prozess und Preload bündeln (CommonJS für Electron). electron und electron-updater bleiben extern.
import { build } from "esbuild";

const common = { bundle: true, platform: "node", format: "cjs", target: "node22", sourcemap: true, logLevel: "info" };
await build({ ...common, entryPoints: ["src/main/index.ts"], outfile: "dist/main/index.js", external: ["electron", "electron-updater"] });
// Preload läuft in der Sandbox: nur „electron“ darf extern bleiben, alles andere muss im Bündel sein.
await build({ ...common, entryPoints: ["src/preload/index.ts"], outfile: "dist/preload/index.js", external: ["electron"] });
