import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./parent-csp-e2e",
  timeout: 15_000,
  use: { baseURL: "http://127.0.0.1:4284" },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
  webServer: {
    command: "node parent-csp-e2e/server.mjs",
    url: "http://127.0.0.1:4284",
    reuseExistingServer: false,
  },
});
