import { expect, test } from "@playwright/test";

test("登录、模板、Vibe Patch、审批、版本与发布核心链路", async ({ page }) => {
  const appName = `E2E 数据巡检 ${Date.now()}`;

  await page.goto("/");
  await page.getByTestId("login-email").fill("demo@yenz.ai");
  await page.getByTestId("login-password").fill("Yenz123!");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("workbench")).toBeVisible();

  await page.getByTestId("new-app").click();
  await page.locator(".template-card").filter({ hasText: "项目数据质量巡检" }).click();
  await page.getByLabel("应用名称").fill(appName);
  await page.getByTestId("create-app-confirm").click();
  await expect(page.getByTestId("workflow-editor")).toBeVisible();
  await expect(page.getByText(appName, { exact: true })).toBeVisible();

  await page.getByTestId("vibe-input").fill(
    "在报告生成后增加项目经理审批，驳回后回到报告节点。",
  );
  await page.getByRole("button", { name: "生成变更预览" }).click();
  await expect(page.getByTestId("patch-preview")).toBeVisible();
  await expect(page.getByText("update_node", { exact: true })).toBeVisible();
  await page.getByTestId("apply-patch").click();
  await expect(page.getByText("项目经理审批", { exact: true })).toBeVisible();

  await page.getByTestId("run-test").click();
  await expect(page.getByText("待审批", { exact: true }).first()).toBeVisible({
    timeout: 15_000,
  });
  await page.getByRole("button", { name: "打开调试页" }).click();
  await expect(page.getByTestId("approve-run")).toBeVisible();
  await page.getByTestId("approve-run").click();
  await expect(page.getByText("成功", { exact: true }).first()).toBeVisible({ timeout: 15_000 });

  await page.locator(".heading-with-back button").click();
  await expect(page.getByTestId("workbench")).toBeVisible();
  await page.getByText(appName, { exact: true }).click();
  await expect(page.getByTestId("workflow-editor")).toBeVisible();
  await page.getByRole("button", { name: "版本" }).click();
  await expect(page.getByRole("heading", { name: "版本与分支" })).toBeVisible();
  await expect(page.getByText("v2", { exact: true })).toBeVisible();

  await page.locator(".heading-with-back button").click();
  await page.getByRole("button", { name: "发布" }).click();
  await expect(page.getByRole("heading", { name: "发布应用" })).toBeVisible();
  await page.getByTestId("publish-app").click();
  await expect(page.getByText("确定性影响报告")).toBeVisible();
  await page.getByTestId("confirm-publish").click();
  await expect(page.getByText("应用页面与 API 已就绪")).toBeVisible();
});
