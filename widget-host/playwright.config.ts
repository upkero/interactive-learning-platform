import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  timeout: 20_000,
  use: { baseURL: "http://127.0.0.1:4174" },
  projects: [
    // Normalize Chromium text rendering between top-level and iframe surfaces:
    // LCD subpixel antialiasing is only used for the top-level surface.
    { name: "chromium", use: { ...devices["Desktop Chrome"], launchOptions: { args: ["--disable-lcd-text"] } } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
  webServer: {
    command: "node tests/parent-server.mjs",
    url: "http://127.0.0.1:4174",
    reuseExistingServer: false,
  },
});
