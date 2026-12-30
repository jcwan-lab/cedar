import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const { chromium } = createRequire(import.meta.url)("playwright-core");
const browser = await chromium.launch({
  channel: "chrome", headless: true,
  args: ["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
});
try {
  const root = "http://127.0.0.1:" + process.argv[2];
  const page = await browser.newPage();
  page.setDefaultTimeout(5500);
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));
  await page.route("**/*", route => route.request().url().startsWith(root + "/") ? route.continue() : route.abort());
  await page.addInitScript(() => localStorage.setItem("cedar.locale", "zh-CN"));
  await page.goto(root + "/");
  await page.locator("input[autocomplete=username]").fill("admin");
  const password = page.locator("input[type=password]");
  await password.fill(readFileSync(0, "utf8"));
  await password.press("Enter");
  await password.waitFor({ state: "hidden" });
  await page.goto(root + "/projects");
  await page.getByText("ASR Project", { exact: true }).first().click();
  await page.getByRole("button", { name: /新建批次/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("e.g. Batch 02").fill("Browser batch");
  const save = dialog.getByRole("button", { name: "创建批次" });
  assert(await save.isDisabled());
  for (const [index, name] of ["Labellers", "rev1", "ann2"].entries()) {
    const row = dialog.locator("details").nth(index);
    await row.locator("summary").click();
    await row.getByRole("checkbox", { name }).check();
    await row.locator("summary").click();
  }
  await save.click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "步骤分配" }).click();
  await page.getByText("@Labellers", { exact: true }).waitFor();
  await page.getByRole("button", { name: "分配", exact: true }).first().click();
  await dialog.locator("summary").click();
  await dialog.getByRole("checkbox", { name: "Labellers" }).uncheck();
  await dialog.getByRole("checkbox", { name: "ann1" }).check();
  await dialog.getByRole("button", { name: "保存分配" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByText("ann1", { exact: true }).waitFor();
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
