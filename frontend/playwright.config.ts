import { defineConfig, devices } from "@playwright/test";

const mobile = { ...devices["Pixel 7"], viewport: { width: 360, height: 800 } };

export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  expect: { timeout: 10_000 },
  workers: 1,
  forbidOnly: !!process.env.CI,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:13000",
    launchOptions: { executablePath: process.env.CHROMIUM_EXECUTABLE_PATH },
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], colorScheme: "light" },
    },
    { name: "mobile", use: { ...mobile, colorScheme: "light" } },
    { name: "dark", use: { ...mobile, colorScheme: "dark" } },
  ],
});
