const { test, expect } = require("@playwright/test");
const AxeBuilder = require("@axe-core/playwright").default;

const status = {
  configured: true,
  has_password: true,
  has_telegram_token: true,
  username: "person@example.com",
  data_dir: "/data/icloud",
  cookie_dir: "/config",
  cookie_dir_exists: true,
  telegram_chat_id: "-100123456",
  webui_auth_url: "http://localhost:8085",
  file_count: 248,
  total_bytes: 536870912,
  auth: { state: "authenticated", running: false, message: "Signed in successfully." },
  sync: { state: "idle", running: false, message: "Waiting to resume." },
  output: { source: "sync", lines: ["Starting sync", "Downloaded 248 photos"] },
};

async function mockBackend(page) {
  await page.route("**/api/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(status),
    })
  );
  await page.route("**/api/sync/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(status.sync),
    })
  );
  await page.route("**/telegram/detect-chat-id", (route) =>
    route.fulfill({
      status: 303,
      headers: { Location: "/settings?detected=1&chat_id=-100123456" },
    })
  );
  await page.route("**/telegram/test", (route) =>
    route.fulfill({
      status: 303,
      headers: { Location: "/settings?telegram_test=1" },
    })
  );
}

test("dashboard renders and passes accessibility checks", async ({ page }) => {
  await mockBackend(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByText("Downloaded 248 photos")).toBeVisible();

  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});

test("settings contains Telegram chat detection", async ({ page }) => {
  await mockBackend(page);
  await page.goto("/settings");

  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Detect chat ID" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Chat ID" })).toHaveValue("-100123456");

  await page.getByRole("button", { name: "Detect chat ID" }).click();
  await expect(page.getByText("Telegram chat detected: -100123456")).toBeVisible();

  await page.getByRole("button", { name: "Send test notification" }).click();
  await expect(page.getByText("Test Telegram notification sent.")).toBeVisible();

  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
});

test("dashboard visual regression", async ({ page }) => {
  await mockBackend(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page).toHaveScreenshot("dashboard-desktop.png", {
    animations: "disabled",
    fullPage: true,
  });
});

test("settings visual regression", async ({ page }) => {
  await mockBackend(page);
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page).toHaveScreenshot("settings-desktop.png", {
    animations: "disabled",
    fullPage: true,
  });
});
