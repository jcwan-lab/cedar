import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright-core");
import fs from "node:fs";
import assert from "node:assert/strict";
const [port, task, attempt, second, version, reserved, project, oldJob] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const context = await browser.newContext({
    timezoneId: "Asia/Shanghai",
    viewport: { width: 1400, height: 900 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(5500);
  const errors = [],
    writes = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (
      !["GET", "HEAD"].includes(r.method()) &&
      !r.url().includes("/navigator/") &&
      !r.url().includes("/login")
    )
      writes.push(new URL(r.url()).pathname);
  });
  const root = "http://127.0.0.1:" + port;
  await context.route("**/*", (route) =>
    route
      .request()
      .url()
      .startsWith(root + "/")
      ? route.continue()
      : route.abort(),
  );
  await page.addInitScript(() => {
    if (!localStorage.getItem("cedar.locale")) localStorage.setItem("cedar.locale", "zh-CN");
  });
  await page.goto(root + "/");
  await page
    .locator("input[autocomplete=username]")
    .fill(["exporter", "unassigned"].includes(task) ? task : "alice");
  await page.locator("input[type=password]").fill(fs.readFileSync(0, "utf-8"));
  await page.locator("input[type=password]").press("Enter");
  const panel = page.locator(".cedar-nav");
  const open = async () => page.getByRole("button", { name: "CEDAR Navigator", exact: true }).click();
  const send = async (text) => {
    const input = panel.locator("textarea");
    await input.fill(text);
    const answered = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith("/messages"),
    );
    await panel.getByRole("button", { name: "发送" }).click();
    assert.equal((await answered).status(), 200);
    await panel.locator("article").last().waitFor();
  };
  if (task === "unassigned") {
    await page.getByText("尚未加入任何工作区", { exact: true }).first().waitFor();
    await page.keyboard.press("Control+k");
    assert.equal(await page.locator(".cedar-nav").count(), 0);
    assert.equal(await page.getByRole("button", { name: "CEDAR Navigator" }).count(), 0);
  } else if (task === "exporter") {
    await open();
    await send("训练导出");
    await panel.locator("article").last().locator('button[title$="#exports.home"]').click();
    await page.waitForURL(root + "/exports");
  } else if (task === "actions") {
    await open();
    await send("先创建标注项目，然后创建数据集，然后发起评估");
    for (const name of ["创建标注项目", "创建数据集", "发起评估"]) {
      if (name !== "创建标注项目")
        await panel.getByRole("button", { name: "下一步 · " + name, exact: true }).click();
      const form = panel.getByRole("region", { name, exact: true }).last();
      if (name !== "发起评估") await form.getByLabel("名称").fill("Browser " + name);
      if (name === "创建数据集") {
        await form.getByRole("combobox", { name: "目录", exact: true }).selectOption({ index: 1 });
        await form.getByRole("combobox", { name: "模板", exact: true }).selectOption({ index: 1 });
        await form.getByLabel("名称").fill("  ");
        await form.getByText("预览操作").click();
        await panel.getByText(/本步参数未通过校验/).waitFor();
        await panel.getByText("创建成功", { exact: true }).first().waitFor();
        await form.getByLabel("名称").fill("Browser " + name);
      }
      if (name === "发起评估") {
        await form.getByRole("combobox", { name: "测试集", exact: true }).selectOption({ index: 1 });
        await form.getByRole("combobox", { name: "Runner", exact: true }).selectOption({ index: 1 });
        await form.getByRole("combobox", { name: "模型", exact: true }).selectOption({ index: 1 });
      }
      await form.getByText("预览操作").click();
      await form.getByText("待确认").waitFor();
      if (name === "创建标注项目") {
        await form.getByText("修改参数").click();
        await form.getByLabel("名称").fill("Updated project");
        await form.getByText("预览操作").click();
        await form.getByText(/Updated project/).waitFor();
      }
      await form.getByText("确认创建").click();
      await form.getByText(/创建成功|评估已创建/).waitFor();
    }
    await page.reload();
    await open();
    await panel.getByLabel("历史对话").click();
    await panel.getByText("创建项目", { exact: true }).first().click();
    await panel.getByText(/评估已创建/).waitFor();
    let release;
    const hold = new Promise((resolve) => { release = resolve; });
    let intercepted;
    const posted = new Promise((resolve) => { intercepted = resolve; });
    await page.route("**/navigator/conversations/*/messages", async (route) => {
      if (route.request().method() === "POST") {
        intercepted(route.request().postDataJSON().language);
        await hold;
      }
      await route.continue();
    });
    const requesting = send("send an email");
    assert.equal(await posted, "zh-CN");
    await page.getByRole("button", { name: "EN", exact: true }).click();
    release();
    await requesting;
    await panel.getByText("CEDAR 暂不支持此操作。", { exact: true }).waitFor();
    await panel.getByPlaceholder("Ask CEDAR…").fill("创建标注项目");
    await panel.getByRole("button", { name: "Send", exact: true }).click();
    await panel
      .getByRole("region", { name: "Create project" })
      .getByLabel("Name", { exact: true })
      .fill("Cancelled project");
    await panel.getByRole("button", { name: "Review action" }).click();
    await panel.getByRole("button", { name: "Cancel action" }).click();
    await panel.getByText("Cancelled", { exact: true }).waitFor();
    await panel.getByPlaceholder("Ask CEDAR…").fill("create project");
    await panel.getByRole("button", { name: "Send", exact: true }).click();
    const lastProject = panel.getByRole("region", { name: "Create project" }).last();
    await lastProject.getByLabel("Name", { exact: true }).fill("Revoke before confirmation");
    await lastProject.getByRole("button", { name: "Review action" }).click();
    await lastProject.getByRole("button", { name: "Confirm creation" }).click();
    await panel.getByText("Access changed or action unavailable.").waitFor();
    assert.equal(await panel.getByText(/Revoke before confirmation/).count(), 0);
    console.log(
      "Three confirmed writes, edited preview, restored receipts and localized cancellation passed",
    );
  } else if (task === "catalog") {
    const catalog = JSON.parse(fs.readFileSync("apps/api/services/navigator/catalog.yaml", "utf8"));
    for (const { id, zh } of catalog) {
      await open();
      await send(zh);
      const button = panel
        .locator("article")
        .last()
        .locator('button[title$="#' + id + '"]');
      await button.click();
      await panel.waitFor({ state: "hidden" });
      const module = id.split(".")[0];
      if (module === "jobs") {
        await page.getByLabel("Close timeline").click();
      } else {
        await page.waitForURL(root + "/" + (module === "exports" ? "datasets" : module));
        await page.locator("main").waitFor();
      }
    }
    assert.equal(catalog.length, 31);
    await page.evaluate(() => localStorage.setItem("cedar.locale", "en"));
    await page.reload();
    await open();
    await panel.getByPlaceholder("Ask CEDAR…").waitFor();
    await panel.getByRole("button", { name: "History" }).waitFor();
    assert.equal((await panel.boundingBox()).width, 400);
  } else {
    await open();
    await send("算 WER");
    const origin = page.url();
    await panel.locator("textarea").fill("尚未发送的草稿");
    await page.evaluate(() =>
      window.addEventListener("cedar:before-navigate", (event) => event.preventDefault(), { once: true }),
    );
    const blocked = page.waitForResponse(
      (r) => r.url().endsWith("/feedback") && r.request().postDataJSON().navigation === "blocked",
    );
    await panel.getByText("发起评估", { exact: true }).click();
    assert.equal((await blocked).status(), 200);
    assert.equal(page.url(), origin);
    assert.equal(await panel.locator("textarea").inputValue(), "尚未发送的草稿");
    assert.ok(await panel.locator("textarea").evaluate((element) => element === document.activeElement));
    await panel.getByText("发起评估", { exact: true }).click();
    await page.waitForURL("**/evaluations");
    await page.keyboard.press("Control+k");
    await panel.getByText("发起评估", { exact: true }).waitFor();
    await page.keyboard.press("Escape");
    await panel.waitFor({ state: "hidden" });
    await page.goto(root + "/evaluations?runId=" + task + "&attemptId=" + attempt + "&tab=outputs");
    await open();
    await panel.getByText(/关联当前评估/).waitFor();
    const attach = panel.getByRole("checkbox", { name: /关联当前评估/ });
    await attach.uncheck();
    assert.equal(await attach.isChecked(), false);
    await attach.check();
    await send("为什么没有出分？");
    await panel.getByText(/第 1 次执行状态/).waitFor();
    await panel.getByText("查看报告").click();
    await panel.waitFor({ state: "hidden" });
    assert.equal(new URL(page.url()).searchParams.get("attemptId"), attempt);
    await open();
    await panel.getByText("查看快照").click();
    await page.waitForURL("**tab=snapshot");
    await page.locator("#nav-target-" + attempt).waitFor();
    assert.equal(new URL(page.url()).searchParams.get("tab"), "snapshot");
    await open();
    await panel.getByText(/冻结版本 v/).click();
    await page.waitForURL("**/datasets?versionId=*");
    await page.locator("#nav-target-" + version).waitFor();
    await open();
    await panel.getByText(/关联冻结版本/).waitFor();
    await send("当前版本有多少条样本");
    await panel.getByText(/当前冻结版本 v3 包含 2 条样本/).waitFor();
    await send("昨天失败的评估任务");
    await panel.getByText(/2\. Acceptance model/).waitFor();
    for (let i = 0; i < 5; i++) await send("产品指南" + i + "x".repeat(3700));
    await panel
      .getByText(/已整理早期对话/)
      .nth(1)
      .waitFor();
    await page.reload();
    await open();
    await panel.getByLabel("历史对话").click();
    await panel.getByText("评估诊断", { exact: true }).click();
    await send("第二个为什么没有出分？");
    await panel.getByText(/第 2 次执行状态.*12 条预测/).waitFor();
    await panel.getByText("查看快照").last().click();
    await page.locator("#nav-target-" + second).waitFor();
    await open();
    await panel
      .getByText(/冻结版本 v3/)
      .last()
      .click();
    await page.locator("#nav-target-" + version).waitFor();
    await open();
    assert.equal(await panel.getByRole("checkbox", { name: /关联当前评估/ }).count(), 0);
    const followUp = page.waitForRequest((r) => r.method() === "POST" && r.url().endsWith("/messages"));
    await send("刚才用的模型");
    assert.deepEqual((await followUp).postDataJSON().page, { page: "datasets", version_id: version });
    await panel.getByText(/创建任务时记录的模型是 Acceptance model/).waitFor();
    await panel.getByLabel("历史对话").click();
    await panel.getByText("发起评估", { exact: true }).click();
    await panel.getByText("发起评估", { exact: true }).waitFor();
    await send("查找项目 ASR Proj");
    await panel
      .locator("article")
      .last()
      .getByText(/ASR Proj/)
      .click();
    await page.locator("#queue-" + project).waitFor();
    await open();
    await send("我的预留任务");
    await panel
      .locator("article")
      .last()
      .getByText(/Navigator queue/)
      .click();
    await page.locator("#queue-" + reserved).waitFor();
    await page.goBack();
    await page.locator("#queue-" + project).waitFor();
    await page.goForward();
    await page.locator("#queue-" + reserved).waitFor();
    await open();
    await send("异步任务 " + oldJob);
    await panel
      .locator("article")
      .last()
      .getByRole("button", { name: new RegExp(oldJob.slice(0, 8)) })
      .click();
    await page.getByLabel("Close timeline").waitFor();
    await page.locator("#nav-target-" + oldJob).waitFor();
    await page.getByLabel("Close timeline").click();
    await open();
    await panel.locator("textarea").fill("记住，以后看语音评估先展示 WER");
    await panel.getByRole("button", { name: "发送" }).click();
    await panel.getByText(/→ WER/).waitFor();
    const save = panel.getByRole("button", { name: "保存", exact: true });
    page.once("dialog", (d) => d.dismiss());
    await save.click();
    await panel.getByText(/→ WER/).waitFor();
    page.once("dialog", (d) => d.accept());
    const saved = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith("/memories"),
    );
    await save.click();
    assert.equal((await saved).status(), 200);
    await panel.getByText(/→ WER/).waitFor({ state: "hidden" });
    await page.setViewportSize({ width: 375, height: 760 });
    assert.equal((await panel.boundingBox()).width, 375);

    const secondTab = await context.newPage();
    await secondTab.goto(root + "/tasks");
    await secondTab.getByRole("combobox", { name: "工作区", exact: true }).click();
    await secondTab.getByRole("option", { name: /ZZZ Other/ }).click();
    await panel.waitFor({ state: "hidden" });
    await open();
    await panel.getByRole("alert").waitFor();
    assert.equal(await panel.locator("article").count(), 0);
    await secondTab.getByRole("button", { name: "退出登录" }).click();
    await panel.waitFor({ state: "hidden" });
    assert.equal(await page.locator(".cedar-nav article").count(), 0);
    console.log("Web navigation, keyboard, pinned report, version, history and mobile passed");
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
} finally {
  await browser.close();
}
