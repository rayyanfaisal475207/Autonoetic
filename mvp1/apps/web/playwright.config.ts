import { defineConfig, devices } from "@playwright/test";

// End-to-end tests run the production build and mock the API in the browser (page.route),
// so they need no backend. Build first: `npm run build`.
const port = 3100;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  // Reduced motion: the app's CSS then makes animations and transitions instant, so an
  // accessibility check never measures an element mid-fade (a dialog's overlay fading in over
  // the page once made a badge behind it fail colour contrast).
  use: { baseURL: `http://127.0.0.1:${port}`, trace: "retain-on-failure", reducedMotion: "reduce" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npx next start --port ${port}`,
    url: `http://127.0.0.1:${port}/sign-in`,
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
