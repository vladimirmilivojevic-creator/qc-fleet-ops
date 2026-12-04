import { defineConfig, devices } from "@playwright/test";

// End-to-end tests start the real FastAPI backend (SQLite, 1-second simulation ticks) and the built Next.js app.
const python = process.env.PYTHON ?? "python";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  workers: 1, // one shared simulated fleet: tests run one after another
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // prestart = migrations + demo data, exactly like the Docker image and the Vercel build
      command: `${python} -m app.prestart && ${python} -m uvicorn app.main:app --port 8000`,
      cwd: "../backend",
      url: "http://localhost:8000/health",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
      env: {
        DATABASE_URL: "sqlite+aiosqlite:///./e2e.db",
        BCRYPT_ROUNDS: "4",
        SIM_TICK_SECONDS: "1",
      },
    },
    {
      command: "npm run start",
      url: "http://localhost:3000",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
});
