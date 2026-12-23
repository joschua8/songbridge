import { defineConfig } from "@playwright/test";

// End-to-End-Tests: die echte App (Electron + Python-Backend) mit nachgebautem ChurchTools. Start: npm run e2e
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
});
