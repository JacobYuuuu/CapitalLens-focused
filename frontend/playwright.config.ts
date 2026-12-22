import { defineConfig, devices } from "@playwright/test";
import os from "node:os";
import path from "node:path";

// Starts the API (public demo mode, fictional data, a throwaway SQLite file) and the production Next.js
// build, then runs the smoke test against them. Build first with the API address baked in, because the
// standalone build fixes its /api rewrite at build time:  API_URL=http://127.0.0.1:8021 npm run build
// PYTHON points at the backend's interpreter (CI uses the setup-python one; locally backend/.venv/bin/python).
const API_PORT = 8021;
const WEB_PORT = 3021;
const python = process.env.PYTHON ?? "python";
const db = path.join(os.tmpdir(), `capitallens-e2e-${process.pid}.db`);

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, trace: "retain-on-failure", ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } },
  webServer: [
    {
      command: `${python} -m uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      env: { PUBLIC_DEMO: "true", LIVE_DATA_ENABLED: "false", DATABASE_URL: `sqlite:///${db}` },
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: `npx next start -p ${WEB_PORT}`,   // serves .next; the rewrite target comes from the build
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { API_URL: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
