import { expect, test } from "@playwright/test";

test("设置页展示服务端版本、构建时间和永久授权", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("login-email").fill("demo@yenz.ai");
  await page.getByTestId("login-password").fill("Yenz123!");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("workbench")).toBeVisible();

  await page.getByRole("button", { name: "模型与工具" }).click();
  await expect(page.getByRole("heading", { name: "关于 / 授权" })).toBeVisible();
  await expect(page.getByTestId("about-license")).toContainText("v0.8.0");
  await expect(page.getByTestId("about-license")).toContainText(
    "Yenz Studio Community",
  );
  await expect(page.getByText("永久有效", { exact: true })).toBeVisible();
  await expect(page.getByText("无需续期", { exact: true })).toBeVisible();
});
