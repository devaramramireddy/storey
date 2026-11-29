import { defineConfig, devices } from "@playwright/test";

// Needs the Docker dev stack (`make infra-up && make migrate`).
// Starts the API and web app unless they are already running (`make dev`).
export default defineConfig({
  testDir: ".",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://localhost:5173",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // API and worker together, so neither is skipped when the other is already up.
      command:
        'pnpm exec concurrently -k -n api,worker "cd apps/api && uv run uvicorn storey_api.main:app --port 8000" "cd apps/worker && uv run arq storey_worker.main.WorkerSettings"',
      cwd: "../..",
      url: "http://localhost:8000/healthz",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "pnpm --filter @storey/web dev",
      cwd: "../..",
      url: "http://localhost:5173",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
