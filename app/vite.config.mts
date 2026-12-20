import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Oberfläche (Renderer). Main-Prozess und Preload baut scripts/build-main.mjs (esbuild).
export default defineConfig({
  root: "src/renderer",
  base: "./",
  plugins: [react()],
  build: { outDir: "../../dist/renderer", emptyOutDir: true, target: "chrome130" },
  test: {
    root: ".",
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    globals: true,
  },
});
