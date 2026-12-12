import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests/browser",
  workers: 1,
  use: {
    baseURL: process.env.TRANSIT_URL ?? "http://127.0.0.1:8080",
    launchOptions: { executablePath: process.env.CHROME_BIN },
  },
});
