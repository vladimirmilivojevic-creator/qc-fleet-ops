import { expect, test } from "@playwright/test";
import { loginAs } from "./helpers";

test("simulated outage fires an alert, opens an incident and sends Slack/Discord messages", async ({ page }) => {
  await loginAs(page, "Operator");
  await page.getByTestId("start-outage").click();
  await expect(page.getByTestId("start-outage")).toHaveText(/Outage running/);

  // 1-second ticks in e2e: the FPGA alert fires after 3 bad checks
  await expect(page.getByTestId("system-qc-inn-02")).toContainText("outage", { timeout: 30_000 });
  await expect(page.getByTestId("node-qc-inn-02-fpga")).toContainText("CLOCK UNLOCKED");

  await page.getByRole("navigation").getByRole("link", { name: "Alerts" }).click();
  const alerts = page.getByTestId("active-alerts");
  await expect(alerts).toContainText("FPGA reference clock unlocked");
  await expect(alerts).toContainText("qc-inn-02-fpga");
  await expect(page.getByTestId("notifications")).toContainText(
    "FIRING: FPGA reference clock unlocked on qc-inn-02-fpga",
  );

  await page.getByRole("button", { name: "Acknowledge" }).first().click();
  await expect(alerts).toContainText("ack: Markus Steiner");
});

test("a release that fails its health check is rolled back on the canary", async ({ page }) => {
  await loginAs(page, "Operator");
  await page.getByRole("navigation").getByRole("link", { name: "Updates" }).click();
  await page.getByTestId("roll-out-fpga_controller-8.1.0-rc1").click();

  const canary = page.getByTestId("step-qc-lab-01-fpga");
  await expect(canary).toContainText("rolled back", { timeout: 30_000 });
  await expect(canary).toContainText("core device does not answer RPC");
  await expect(page.getByTestId("rollout-status")).toContainText("rolled back");
});

test("a good release waits for approval after the canary, then updates every system", async ({ page }) => {
  await loginAs(page, "Operator");
  await page.getByRole("navigation").getByRole("link", { name: "Updates" }).click();
  await page.getByTestId("roll-out-switch-4.2.1").click();

  await expect(page.getByTestId("approve-rollout")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("approve-rollout").click();
  await expect(page.getByTestId("rollout-status")).toContainText("completed", { timeout: 45_000 });
  await expect(page.getByTestId("step-qc-inn-03-sw")).toContainText("Healthy on 4.2.1");
});

test("restore test verifies the newest backup", async ({ page }) => {
  await loginAs(page, "Operator");
  await page.getByRole("navigation").getByRole("link", { name: "Backups" }).click();
  await expect(page.getByText("Fleet Ops database").first()).toBeVisible();
  await page.getByRole("button", { name: "Run restore test" }).first().click();
  await expect(page.getByTestId("restore-tests")).toContainText("Database snapshot loads with the expected row counts");
});
