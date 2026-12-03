import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./frame-e2e",
  timeout: 20_000,
  use: { baseURL: "http://127.0.0.1:4174" },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
  webServer: {
    command: "./node_modules/.bin/vite .. --config ./vite.config.ts --host 127.0.0.1 --port 4174 --strictPort",
    url: "http://127.0.0.1:4174/widget-host/frame-e2e/",
    reuseExistingServer: false,
  },
});
