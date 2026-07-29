import { expect, test } from "@playwright/test";

test("dev 直发、staging 审批并提升到 prod", async ({ page }) => {
  const appName = `E2E 多环境治理 ${Date.now()}`;

  await page.goto("/");
  await page.getByTestId("login-email").fill("demo@yenz.ai");
  await page.getByTestId("login-password").fill("Yenz123!");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("workbench")).toBeVisible();

  await page.getByTestId("new-app").click();
  await page.getByRole("tab", { name: "空白画布" }).click();
  await page.getByLabel("应用名称").fill(appName);
  await page.getByTestId("create-app-confirm").click();
  await expect(page.getByTestId("workflow-editor")).toBeVisible();

  await page.getByRole("button", { name: "发布" }).click();
  await expect(page.getByRole("heading", { name: "发布应用" })).toBeVisible();
  await expect(page.getByTestId("environment-dev")).toContainText("DEV");
  await expect(page.getByTestId("environment-staging")).toContainText("STAGING");
  await expect(page.getByTestId("environment-prod")).toContainText("PROD");

  await page.getByTestId("publish-app").click();
  await page.getByTestId("confirm-publish").click();
  await expect(page.getByText("应用页面与 API 已就绪")).toBeVisible();

  await page.getByTestId("environment-staging").click();
  await page.getByTestId("publish-app").click();
  await expect(page.getByText("确定性影响报告")).toBeVisible();
  await page.getByTestId("confirm-publish").click();
  await expect(page.getByText("发布申请已进入审批队列")).toBeVisible();
  await page.getByTestId("approve-deployment").click();
  await expect(page.getByText("环境已生效").first()).toBeVisible();

  await page.getByTestId("environment-prod").click();
  await page
    .getByRole("button", { name: "从 staging 提升到 prod（仍需审批）" })
    .click();
  await page.getByTestId("confirm-publish").click();
  await expect(page.getByText("发布申请已进入审批队列")).toBeVisible();
  await page.getByTestId("approve-deployment").click();
  await expect(page.getByText("当前 v1")).toHaveCount(3);
});
