// App-Symbole aus dem Logo des Design Systems erzeugen (wird vor jedem Build ausgeführt, nicht von Hand pflegen).
//   build/icon.png  1024 px mit Rand -> macOS (.icns erzeugt electron-builder daraus), Linux
//   build/icon.ico  16–256 px -> Windows (App, Installer, Fenster, Taskleiste)
// Ab 32 px das volle App-Symbol; für 16 und 24 px die vereinfachte Marke („klein“) auf demselben Grund,
// weil die Leisten des vollen Logos dort verschwimmen (siehe assets/Logo/README.md).
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";
import pngToIco from "png-to-ico";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const logo = join(root, "src/design-system/assets/Logo");
const out = join(root, "build");

const appIcon = await readFile(join(logo, "songbridge-app-icon.svg"));
const small = (await readFile(join(logo, "songbridge-klein-dunkel.svg"), "utf8"))
  .replace(/<svg[^>]*>/, "").replace("</svg>", "");
// Grund und Eckenradius wie im App-Symbol (rx 230 von 1024), Marke mit etwas Rand.
const smallIcon = Buffer.from(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" rx="5.4" fill="#0f1011"/>` +
  `<g transform="translate(1.5 1.5) scale(0.875)">${small}</g></svg>`);

// density so, dass das SVG genau in Zielgröße gerastert wird (scharf, ohne riesige Zwischenbilder).
const render = (svg, viewBox, size) =>
  sharp(svg, { density: (72 * size) / viewBox }).resize(size, size).png().toBuffer();

await mkdir(out, { recursive: true });
// macOS: Symbole sitzen auf einem 824-px-Raster mit Rand (Apple-Vorlage), sonst wirkt es im Dock zu groß.
const macBody = await render(appIcon, 1024, 824);
await writeFile(join(out, "icon.png"), await sharp({ create: { width: 1024, height: 1024, channels: 4,
  background: { r: 0, g: 0, b: 0, alpha: 0 } } }).composite([{ input: macBody, left: 100, top: 100 }]).png().toBuffer());
const sizes = [16, 24, 32, 48, 64, 128, 256];
const pngs = await Promise.all(sizes.map((s) => (s < 32 ? render(smallIcon, 24, s) : render(appIcon, 1024, s))));
await writeFile(join(out, "icon.ico"), await pngToIco(pngs));
console.log(`Symbole erzeugt: build/icon.png, build/icon.ico (${sizes.join(", ")} px)`);
