const { defineConfig, devices } = require("@playwright/test");

module.exports = defineConfig({
  testDir: "./tests/ui",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: [["html", { open: "never" }], ["list"]],
  use: {
    baseURL: "http://127.0.0.1:8085",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: "python -m uvicorn app.main:app --host 127.0.0.1 --port 8085",
    url: "http://127.0.0.1:8085/settings",
    reuseExistingServer: !process.env.CI,
    timeout: 120000,
    env: {
      ICLOUD_USERNAME: "person@example.com",
      ICLOUD_DATA_DIR: "/data/icloud",
      TELEGRAM_BOT_TOKEN: "123:token",
      TELEGRAM_CHAT_ID: "-100123456",
      WEBUI_AUTH_URL: "http://localhost:8085",
      WEBUI_CONFIG_PATH: "./test-config/settings.json",
      WEBUI_KEY_PATH: "./test-config/.secret.key",
    },
  },
  outputDir: "test-results",
});
