import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests",
  timeout: 180_000, // a scheduled post waits for the once-a-minute publishing sweep
  expect: { timeout: 30_000 }, // a busy computer needs over 20 s to update nine open tabs; nothing is retried
  workers: 2,
  retries: 0, // a flaky test is a failure to look into, not to repeat until it passes
  forbidOnly: !!process.env.CI,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:8090",
    channel: "chromium",
    viewport: { width: 1360, height: 860 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    timezoneId: "Asia/Karachi",
  },
});
