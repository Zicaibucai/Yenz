import path from "node:path";

import { expect, test } from "@playwright/test";

test("知识文档切分检索并随 dev 发布冻结快照", async ({ page }) => {
  const appName = `E2E 知识治理 ${Date.now()}`;

  await page.goto("/");
  await page.getByTestId("login-email").fill("demo@yenz.ai");
  await page.getByTestId("login-password").fill("Yenz123!");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("workbench")).toBeVisible();

  await page.getByTestId("new-app").click();
  await page
    .locator(".template-card")
    .filter({ hasText: "企业制度问答" })
    .click();
  await page.getByLabel("应用名称").fill(appName);
  await page.getByTestId("create-app-confirm").click();
  await expect(page.getByTestId("workflow-editor")).toBeVisible();

  await page.locator(".flow-node").filter({ hasText: "检索知识库" }).click();
  await page.getByTestId("manage-knowledge").click();
  await expect(page.getByTestId("knowledge-page")).toBeVisible();

  await page.getByLabel("知识文档").setInputFiles(
    path.resolve(
      "..",
      "examples",
      "modeling-eval",
      "documents",
      "02-daxinganling-procurement.txt",
    ),
  );
  await page.getByRole("button", { name: "上传并建立索引" }).click();
  await expect(
    page.locator(".knowledge-document-row strong").filter({
      hasText: "02-daxinganling-procurement.txt",
    }),
  ).toBeVisible();

  await page
    .getByLabel("测试问题")
    .fill("单次采购金额达到1万元如何审批");
  await page.getByTestId("knowledge-search").click();
  await expect(page.getByText("得分", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("[1]", { exact: true })).toBeVisible();

  await page.locator(".heading-with-back button").click();
  await expect(page.getByTestId("workflow-editor")).toBeVisible();
  await page.getByRole("button", { name: "发布" }).click();
  await expect(page.getByText("冻结知识库快照")).toBeVisible();
  await page.getByTestId("publish-app").click();
  await page.getByTestId("confirm-publish").click();
  await expect(page.getByText("应用页面与 API 已就绪")).toBeVisible();
  await expect(page.getByText(/已冻结知识/)).toBeVisible();
});
