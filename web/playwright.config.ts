import { defineConfig, devices } from "@playwright/test";

const useExternalServices = process.env.PLAYWRIGHT_EXTERNAL === "1";

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  expect: { timeout: 8_000 },
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: useExternalServices ? undefined : [
    {
      command: "../server/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000",
      cwd: "../server",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: true,
      timeout: 30_000,
    },
    {
      command: "npm run dev",
      url: "http://localhost:3000",
      reuseExistingServer: true,
      timeout: 45_000,
    },
  ],
});
