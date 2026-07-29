import { expect, test } from "@playwright/test";

test("模拟运行高亮路径并完成同一删除变更的治理对比", async ({ page }) => {
  const appName = `E2E 干跑治理 ${Date.now()}`;

  await page.goto("/");
  await page.getByTestId("login-email").fill("demo@yenz.ai");
  await page.getByTestId("login-password").fill("Yenz123!");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("workbench")).toBeVisible();

  await page.getByTestId("new-app").click();
  await page
    .locator(".template-card")
    .filter({ hasText: "项目数据质量巡检" })
    .click();
  await page.getByLabel("应用名称").fill(appName);
  await page.getByTestId("create-app-confirm").click();
  await expect(page.getByTestId("workflow-editor")).toBeVisible();

  await page.getByTestId("open-dry-run").click();
  await expect(page.getByTestId("dry-run-panel")).toBeVisible();
  await page.getByTestId("start-dry-run").click();
  await expect(page.getByText("逐节点预测")).toBeVisible();
  await expect(page.getByText("模拟数据 / SIMULATED DATA").first()).toBeVisible();
  await expect(page.locator(".flow-node.status-simulated").first()).toBeVisible();
  await expect(page.locator(".simulation-path-edge").first()).toHaveClass(
    /simulation-path-edge/,
  );

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出模拟 JSON" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("SIMULATED-dry-run-");

  await page.getByTestId("governance-comparison").click();
  await expect(page.getByText("发布前拦截", { exact: true })).toBeVisible();
  await expect(
    page.getByText("正式失败已在 experiment 候选分支中提前发现"),
  ).toBeVisible();
  await expect(page.getByText(/失败运行 ID/)).toBeVisible();
  await expect(page.getByText("DIRECT_FORMAL_DEMO")).toBeVisible();
});
