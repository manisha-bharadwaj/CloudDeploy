import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:5173",
    headless: true,
    ...(process.env.CI || process.env.PW_CHANNEL === "chromium"
      ? {}
      : { channel: process.env.PW_CHANNEL || "chrome" }),
  },
});
