import { defineConfig, devices } from "@playwright/test";

// Smoke test of the built app in the engines the tablets use: Chromium (the Lenovo, laptop) and
// WebKit (the iPad's engine, also behind Chrome on iOS). The hub API is stubbed in the tests.
export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e-results/artifacts",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:4173",
    timezoneId: "Europe/Copenhagen", // the home time zone, so the clock and dates are the same everywhere
    locale: "en-GB",
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
  webServer: {
    command: "VITE_E2E_FIXTURES=1 npm run build && npm run preview -- --host 127.0.0.1 --port 4173 --strictPort",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
