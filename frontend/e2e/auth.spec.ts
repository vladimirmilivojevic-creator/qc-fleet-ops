import { expect, test } from "@playwright/test";
import { loginAs } from "./helpers";

test("login page offers one-click demo accounts", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByText("API online")).toBeVisible({ timeout: 30_000 });
  for (const role of ["Operator", "Admin", "Viewer"]) {
    await expect(page.getByRole("button", { name: new RegExp(`Log in as ${role}`) })).toBeVisible();
  }
});

test("viewer sees the fleet but cannot start the outage", async ({ page }) => {
  await loginAs(page, "Viewer");
  await expect(page.getByRole("heading", { name: "Fleet overview" })).toBeVisible();
  await expect(page.getByTestId("system-qc-inn-01")).toBeVisible();
  await expect(page.getByTestId("node-qc-inn-01-fpga")).toContainText("clock locked");
  await expect(page.getByText("Log in as operator to start it")).toBeVisible();
  await expect(page.getByTestId("start-outage")).toHaveCount(0);
});

test("public status page works without login", async ({ page }) => {
  await page.goto("/status");
  await expect(page.getByTestId("status-qc-inn-01")).toContainText("Uptime 30 d");
  await expect(page.getByText("Recent incidents")).toBeVisible();
});

test("system page shows uptime, MTTR and the nodes of rack A", async ({ page }) => {
  await loginAs(page, "Viewer");
  await page.getByTestId("system-qc-lab-01").click();
  await expect(page.getByRole("heading", { name: /qc-lab-01/ })).toBeVisible();
  await expect(page.getByText("MTTR (30 days)")).toBeVisible();
  await expect(page.getByText("ping + SSH + systemd unit artiq_master")).toBeVisible();
});
