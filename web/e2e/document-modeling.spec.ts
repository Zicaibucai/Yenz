import { expect, test } from "@playwright/test";

test("公开制度文档经三趟人工确认后创建带证据链的流程", async ({
  page,
}) => {
  const appName = `E2E 公开采购制度 ${Date.now()}`;

  await page.goto("/");
  await page.getByTestId("login-email").fill("demo@yenz.ai");
  await page.getByTestId("login-password").fill("Yenz123!");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("workbench")).toBeVisible();

  await page.getByTestId("new-app").click();
  await page.getByRole("tab", { name: "AI 文档建模" }).click();
  await page.getByLabel("应用名称").fill(appName);
  await page
    .locator('input[type="file"]')
    .setInputFiles(
      "../examples/modeling-eval/documents/02-daxinganling-procurement.txt",
    );
  await page.getByRole("button", { name: "第一趟：抽取实体" }).click();

  await expect(
    page.getByRole("heading", { name: "第一趟 · 确认实体" }),
  ).toBeVisible({ timeout: 15_000 });
  const lowEntity = page.locator(".modeling-review-item.low").first();
  if (await lowEntity.count()) {
    await expect(lowEntity.locator('input[type="checkbox"]')).not.toBeChecked();
  }
  await selectAllUnchecked(page);
  await page
    .getByRole("button", { name: "确认实体并抽取流转关系" })
    .click();

  await expect(
    page.getByRole("heading", { name: "第二趟 · 确认流转关系" }),
  ).toBeVisible({ timeout: 15_000 });
  await selectAllUnchecked(page);
  await page
    .getByRole("button", { name: "确认关系并编译 DSL Patch" })
    .click();

  await expect(
    page.getByRole("heading", { name: "第三趟 · 确认 DSL Patch" }),
  ).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("候选草稿校验通过")).toBeVisible();
  await expect(page.getByText("低置信度").first()).toBeVisible();
  await selectAllUnchecked(page);
  await page
    .getByRole("button", { name: "人工确认并创建应用版本" })
    .click();

  await expect(page.getByTestId("workflow-editor")).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText(appName, { exact: true })).toBeVisible();
  await page.getByText("提交采购申请", { exact: true }).click();
  await expect(page.locator(".node-evidence")).toBeVisible();
  await page.locator(".node-evidence summary").click();
  await expect(
    page.locator(".node-evidence").getByText("AI 依据"),
  ).toBeVisible();
});

async function selectAllUnchecked(
  page: import("@playwright/test").Page,
) {
  const unchecked = page.locator(
    '.modeling-review input[type="checkbox"]:not(:checked)',
  );
  while ((await unchecked.count()) > 0) {
    await unchecked.first().check();
  }
}
