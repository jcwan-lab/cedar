import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright-core");
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import assert from "node:assert/strict";
const [port, task, attempt, second, version, reserved, project, oldJob, jobNumber] = process.argv.slice(2);
const profile = task === "zoom" ? fs.mkdtempSync(path.join(os.tmpdir(), "cedar-zoom-")) : null;
const options = {
  channel: "chrome",
  headless: true,
  args: ["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
};
let closer;
try {
  let context;
  if (profile) {
    fs.mkdirSync(path.join(profile, "Default"));
    fs.writeFileSync(
      path.join(profile, "Default", "Preferences"),
      JSON.stringify({
        partition: { default_zoom_level: { x: Math.log(2) / Math.log(1.2) } },
      }),
    );
    context = closer = await chromium.launchPersistentContext(profile, {
      ...options,
      viewport: null,
      args: [...options.args, "--window-size=1440,900"],
    });
  } else {
    const browser = (closer = await chromium.launch(options));
    context = await browser.newContext({
      timezoneId: "Asia/Shanghai",
      viewport: { width: 1440, height: 900 },
    });
  }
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
  await page.locator("input[autocomplete=username]").waitFor();
  await page.keyboard.press("Control+k");
  assert.equal(await page.locator(".cedar-nav, .cedar-nav-trigger").count(), 0);
  await page
    .locator("input[autocomplete=username]")
    .fill(["exporter", "unassigned", "platform"].includes(task) ? task : "alice");
  await page.locator("input[type=password]").fill(fs.readFileSync(0, "utf-8"));
  await page.locator("input[type=password]").press("Enter");
  const panel = page.locator(".cedar-nav");
  const open = async () => page.getByRole("button", { name: "CEDAR Navigator", exact: true }).click();
  const recordId = (id) => page.locator('bdi[title="UUID ' + id + '"]').first();
  const verifyId = async (id) => {
    const field = recordId(id);
    await field.waitFor();
    const number = await field.innerText();
    assert.match(number, /^[1-9][0-9]*$/);
    assert.equal(await field.evaluate(el => el.closest('button, [role="button"]') === null), true);
    return number;
  };
  const checkPlacement = async (trigger, menu) => {
    const field = await trigger.boundingBox();
    const popup = await menu.boundingBox();
    const { width, height } = page.viewportSize();
    assert.ok(popup.y >= 0 && popup.y + popup.height <= height);
    assert.ok(popup.x >= 0 && popup.x + popup.width <= width);
    const above = popup.y < field.y;
    const gap = above ? field.y - popup.y - popup.height : popup.y - field.y - field.height;
    assert.ok(Math.abs(gap - 6) < 1, `Unexpected gap: ${gap}`);
    return above;
  };
  const choose = async (trigger, value) => {
    await trigger.click();
    const menu = page.getByRole("listbox");
    const option =
      value === undefined
        ? menu.locator('[role="option"]:not([value=""])').first()
        : menu.locator(`[role="option"][value="${value}"]`);
    await option.waitFor();
    await checkPlacement(trigger, menu);
    if (process.env.NAV_SCREENSHOTS && (await trigger.getAttribute("aria-label")) === "测试集") {
      await panel.screenshot({
        path: process.env.NAV_SCREENSHOTS + "/evaluation-select.png",
        animations: "disabled",
      });
    }
    await option.click();
    await menu.waitFor({ state: "hidden" });
  };
  const send = async (text) => {
    const input = panel.locator("textarea");
    await input.fill(text);
    const answered = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith("/messages"),
    );
    await panel.getByRole("button", { name: "发送" }).click();
    const response = await answered;
    assert.equal(response.status(), 200);
    if (task !== "gemini" && task !== "memory") {
      await panel.locator(".nav-working").waitFor({ state: "hidden" });
      await panel.getByRole("button", { name: /^(发送|Send)$/ }).waitFor();
    }
    await panel.locator("article").last().waitFor();
  };
  const pickEvaluation = async (form) => {
    const dataset = form.getByRole("combobox", { name: "测试集", exact: true });
    await form.getByText("预览操作").click();
    await page.getByRole("listbox", { name: "测试集" }).waitFor();
    assert.ok(await dataset.evaluate((field) => field === document.activeElement));
    await page.keyboard.press("Escape");
    await page.getByRole("listbox").waitFor({ state: "hidden" });
    assert.ok(await panel.isVisible());
    await choose(dataset);
    await choose(form.getByRole("combobox", { name: "Runner", exact: true }));
    await choose(form.getByRole("combobox", { name: "模型", exact: true }));
  };
  if (task === "downloads") {
    await page.locator(".cedar-nav-trigger").waitFor();
    const zip = async (button) => {
      const download = page.waitForEvent("download", { timeout: 15000 });
      await button.click();
      const file = await download;
      assert.equal(await file.failure(), null);
      assert.equal(fs.readFileSync(await file.path()).subarray(0, 2).toString(), "PK");
    };
    for (const [route, question, title] of [
      ["datasets", "帮我下载数据集id 为 " + process.env.NAV_TEST_DATASET + " 的数据", "数据集导出"],
      ["projects", "帮我下载标注项目 ASR Proj 的数据", "标注项目导出"],
    ]) {
      await page.goto(root + "/" + route);
      await open();
      await send(question);
      const card = panel.getByRole("region", { name: title, exact: true }).last();
      await card.waitFor();
      if (route === "datasets") {
        assert.match(await card.locator("select").first().locator("option:checked").innerText(), /Speech Benchmark/);
        const version = card.getByLabel("冻结版本");
        await version.selectOption(await version.locator("option").filter({hasText:"TEST"}).getAttribute("value"));
      } else {
        assert.match(await card.locator("select").first().locator("option:checked").innerText(), /ASR Proj/);
        await card.getByLabel("批次").selectOption({index:1});
        await card.getByLabel("标注状态").selectOption("all");
        await card.getByText("已通过标注 JSONL").waitFor();
        await zip(card.getByText("下载原始数据 ZIP"));
      }
      if (route === "datasets") {
        await card.locator("summary").click();
        await card.getByText("添加规则").click();
        assert.ok(await card.getByText("预览导出").isDisabled());
        await card.getByLabel("输出列名").fill("sample");
        await card.getByLabel("来源字段").fill("stable_sample_key");
      }
      await card.getByLabel("格式").selectOption("csv");
      await card.getByLabel("包含附件").uncheck();
      const count = writes.length;
      await card.getByText("预览导出").click();
      assert.equal(writes.length, count);
      await zip(card.getByText("确认导出并下载"));
      assert.equal(writes.length, count + 1);
      assert.match(writes.pop(), route === "datasets" ? /\/exports$/ : /\/projects\/[^/]+\/export$/);
      await zip(card.getByRole("button", { name: "下载", exact: true }).first());
      assert.equal(writes.length, count);
      // Simulate access being revoked after the history was displayed.
      await page.route("**/exports/*", r => r.fulfill({status:403,json:{}}), {times:1});
      await card.getByRole("button", { name: "下载", exact: true }).first().click();
      await card.getByRole("alert").waitFor();
      assert.equal(writes.length, count);
      assert.ok(page.url().startsWith(root + "/" + route));
      await page.setViewportSize({width:390,height:844});
      assert.ok(await card.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
      await panel.getByRole("button", { name: "导出与下载", exact: true }).click();
      await panel.locator("article").last().getByRole("region",{name:title}).waitFor();
      assert.equal(writes.length, 0);
    }
  } else if (task === "select") {
    await page.locator(".cedar-nav-trigger").waitFor();
    await page.goto(root + "/evaluations");
    await open();
    await panel.locator(".nav-actions").getByText(/发起评估/).click();
    const form = panel.getByRole("region", { name: "发起评估", exact: true }).last();
    await pickEvaluation(form);
    const model = form.getByRole("combobox", { name: "模型", exact: true });
    await model.press("ArrowDown");
    const list = page.getByRole("listbox", { name: "模型" });
    await list.getByRole("option", { selected: true }).waitFor();
    await page.keyboard.press("Enter");
    await list.waitFor({ state: "hidden" });
    await form.getByText("预览操作").click();
    await form.getByText("待确认").waitFor();
    await form.getByText("取消操作").click();
    await form.getByText("已取消", { exact: true }).waitFor();

    await page.setViewportSize({ width: 375, height: 660 });
    await page.goto(root + "/projects");
    await open();
    const actions = panel.getByRole("combobox", { name: "本页操作" });
    await actions.click();
    const menu = page.getByRole("listbox");
    await menu.waitFor();
    assert.ok(await checkPlacement(actions, menu), "Footer menu should open above");
    await menu.locator('[value="projects.export"]').click();
    const exportForm = panel.getByRole("region", { name: "创建项目导出" }).last();
    await choose(exportForm.getByRole("combobox", { name: "目标" }));
    const format = exportForm.getByRole("combobox", { name: "格式", exact: true });
    await format.click();
    await menu.waitFor();
    const transcript = panel.locator(".nav-transcript");
    const before = await format.boundingBox();
    await transcript.evaluate((el) => { el.scrollTop += el.scrollTop > 20 ? -16 : 16; });
    await page.waitForFunction(
      ({ y }) => {
        const trigger = document.querySelector('.cedar-nav [aria-expanded="true"][role="combobox"]');
        const list = document.querySelector('[role="listbox"]');
        if (!trigger || !list) return false;
        const field = trigger.getBoundingClientRect();
        const popup = list.getBoundingClientRect();
        return field.y !== y && Math.abs(Math.max(popup.top - field.bottom, field.top - popup.bottom) - 6) < 1;
      },
      { y: before.y },
    );
    await checkPlacement(format, menu);
    await menu.locator('[value="csv"]').click();
    assert.equal(await format.evaluate((el) => new FormData(el.form).get("params.format")), "csv");

    await page.evaluate(() => localStorage.setItem("cedar.locale", "en"));
    await page.goto(root + "/evaluations");
    await open();
    await panel.locator(".nav-actions").getByText(/Start evaluation/).click();
    const dataset = panel.getByRole("combobox", { name: "Test dataset" }).last();
    await dataset.click();
    await menu.getByRole("option").first().waitFor();
    assert.equal(await checkPlacement(dataset, menu), false);
    const popup = await menu.boundingBox();
    const runner = await panel.getByRole("combobox", { name: "Runner", exact: true }).last().boundingBox();
    assert.ok(popup.y + popup.height < runner.y, "Menu must leave the Runner field visible");
    assert.ok(await panel.locator(".nav-latest").isHidden());
    if (process.env.NAV_SCREENSHOTS) {
      await panel.screenshot({
        path: process.env.NAV_SCREENSHOTS + "/evaluation-select-en.png",
        animations: "disabled",
      });
    }
    await page.keyboard.press("Tab");
    await menu.waitFor({ state: "hidden" });
  } else if (task === "memory") {
    await open();
    const button = name => panel.getByRole("button", { name, exact: true });
    const prompt = "我想请你以后看语音评估先展示 WER";
    await send(prompt);
    await button("不保存").click();
    await panel.getByText("未保存", {exact: true}).waitFor();
    await button("管理记忆").click();
    await panel.getByText(/已保存的记忆 · 0/).waitFor();
    assert.equal(await panel.getByRole("combobox").count(), 0);
    await button("← 返回").click();
    await send(prompt);
    await button("记住").click();
    await panel.getByText("已记住", {exact: true}).waitFor();
    await button("管理记忆").click();
    await panel.getByText("看语音评估先展示 WER", {exact: true}).waitFor();
    await button("修改").click();
    await panel.getByRole("textbox", {name:"修改"}).fill("看语音评估先展示 CER");
    await button("保存").click();
    await panel.getByText("看语音评估先展示 CER", {exact:true}).waitFor();
    const toggle = panel.getByRole("switch", {name:"长期记忆"});
    await toggle.click();
    await panel.getByText(/已暂停记忆建议/).waitFor();
    await button("← 返回").click();
    assert.equal(await panel.getByText("本轮忽略记忆").count(), 0);
    await button("管理记忆").click();
    await toggle.click();
    await panel.getByText(/仅在你确认后保存/).waitFor();
    page.once("dialog", d => d.accept());
    await button("删除").click();
    await panel.getByText(/已保存的记忆 · 0/).waitFor();
  } else if (task === "consent") {
    await open();
    const posts = [];
    page.on("request", r => {
      if (r.method() === "POST" && r.url().endsWith("/messages")) posts.push(r.postDataJSON());
    });
    const input = panel.locator("textarea");
    await input.fill("你好");
    page.once("dialog", dialog => dialog.dismiss());
    await panel.getByRole("button", { name: "发送" }).click();
    assert.equal(await input.inputValue(), "你好");
    assert.equal(posts.length, 0);
    page.once("dialog", dialog => {
      assert.match(dialog.message(), /Gemini/);
      return dialog.accept();
    });
    await send("你好");
    await panel.getByText("你好，我是 Navigator。", { exact: true }).waitFor();
    assert.equal(posts.length, 1);
    assert.equal(posts[0].external_consent, true);
  } else if (task === "gemini") {
    await page.getByText(/用户权限 .*User ACL/).first().click();
    await open();
    const shortcut = panel.getByRole("button", {name:"成员统计",exact:true});
    await shortcut.waitFor();
    const requests = [], statusChecks = [];
    page.on("request", request => {
      if (request.method() === "GET" && request.url().includes("/requests/")) statusChecks.push(request.url());
      if (request.method() === "POST" && request.url().endsWith("/messages")) requests.push(request.postDataJSON());
    });
    const first = send("你好");
    const working = panel.locator(".nav-working");
    await working.getByText("正在生成回答").waitFor();
    assert.equal(await panel.getByText("你好", {exact:true}).count(), 1);
    assert.equal(await panel.locator(".nav-question").count(), 1);
    if (process.env.NAV_SCREENSHOTS)
      await panel.screenshot({ path: process.env.NAV_SCREENSHOTS + "/working.png" });
    await first;
    const typing = panel.locator('.nav-answer[aria-busy="true"]');
    await typing.locator("strong").waitFor();
    assert.equal(await typing.innerText(), "你好！");
    assert.equal(await typing.locator("button").count(), 0);
    assert.ok(await panel.getByRole("button",{name:"停止生成"}).isVisible());
    await panel.locator('.nav-answer:not([aria-busy])').filter({hasText:"你好！ 我是 CEDAR Navigator。"}).waitFor();
    assert.equal(await typing.count(),0);
    assert.equal(await working.count(), 0);
    assert.equal(statusChecks.length, 0);
    // Drop only the terminal event after a real run. Recover by ID, without another POST.
    const dropFinal = async route => {
      if (route.request().method() !== "POST") return route.continue();
      const response = await route.fetch();
      assert.ok(response.headers()["content-type"].includes("text/event-stream"));
      const [partial, result] = (await response.text()).split("event: result");
      assert.ok(result);
      assert.ok(!partial.includes("workspace members"));
      await route.fulfill({response, body: partial});
    };
    await page.route("**/messages", dropFinal);
    await send("How many users are there?");
    await panel.locator('[lang="en"]').filter({hasText:"workspace members"}).waitFor();
    await page.unroute("**/messages", dropFinal);
    assert.equal(statusChecks.length, 1);
    assert.ok(statusChecks[0].endsWith(requests[1].request_id));
    // Use a synthetic display payload to cover GFM without sending fixture prose to a provider.
    const markdown = [
      "## 成员统计", "当前工作区共有 **2 名成员**。", "",
      "| 角色 | 人数 |", "| --- | ---: |", "| 管理员 | 2 |", "",
      "1. 打开 **权限管理**。", "2. 查看 `成员` 列表。", "",
      "> 仅统计当前工作区。", "", "```json", '{"total": 2, "workspace": "Synthetic Workspace with a very long name"}', "```", "",
      "[不可跳转](javascript:alert(1)) ![图片](https://invalid.example/p.png) <script>alert(1)</script>",
    ].join("\n");
    await page.route("**/messages", async route => {
      if (route.request().method() !== "GET") return route.continue();
      const response = await route.fetch();
      const items = await response.json();
      if (items.at(-1)?.role === "assistant" && items.at(-2)?.text === "当前有多少用户")
        items.at(-1).text = markdown;
      await route.fulfill({response, json:items});
    });
    await send("当前有多少用户");
    const content = panel.locator(".nav-markdown").last();
    await content.locator("h2").waitFor();
    assert.equal(await content.getAttribute("lang"),"zh-CN");
    assert.equal(await content.locator("strong").first().innerText(), "2 名成员");
    assert.equal(await content.locator("ol li").count(),2);
    assert.equal(await content.locator("table td").count(),2);
    assert.equal(await content.locator("blockquote").count(),1);
    assert.equal(await content.locator("pre code").count(),1);
    assert.equal(await content.locator("img, a, script").count(),0);
    assert.equal(await panel.locator("article small").count(),0);
    assert.equal(await panel.locator("article,footer").getByText(/^(Navigator|位置错误|Wrong destination)$/).count(),0);
    assert.equal(await panel.getByText("Gemini", {exact:true}).count(), 0);
    const transcript = panel.locator(".nav-transcript");
    await panel.getByRole("button",{name:"跳到最新消息"}).waitFor();
    assert.ok(await content.locator("h2").evaluate(el => el.getBoundingClientRect().top >= el.closest(".nav-transcript").getBoundingClientRect().top));
    if (process.env.NAV_SCREENSHOTS)
      await panel.screenshot({ path: process.env.NAV_SCREENSHOTS + "/markdown.png" });
    await page.setViewportSize({width:375,height:760});
    assert.ok(await transcript.evaluate(el => el.scrollWidth <= el.clientWidth));
    assert.ok(await content.locator("pre").evaluate(el => el.scrollWidth > el.clientWidth));
    await page.setViewportSize({width:1440,height:900});
    await transcript.evaluate(el => { el.scrollTop = 0; });
    await panel.getByRole("button",{name:"跳到最新消息"}).click();
    await panel.locator(".nav-latest").waitFor({state:"hidden"});
    assert.ok(await transcript.evaluate(el => el.scrollHeight - el.clientHeight - el.scrollTop < 2));
    await page.evaluate(() => {
      Object.defineProperty(navigator, "clipboard", { value: {
        writeText: async value => { window.copiedAnswer = value; },
        readText: async () => window.copiedAnswer,
      }});
    });
    await panel.getByRole("button",{name:"复制回答"}).last().click();
    await panel.getByRole("button",{name:"已复制"}).waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()),markdown);
    await page.unroute("**/messages");
    await panel.locator("textarea").fill("停止本次请求");
    await panel.getByRole("button", {name:"发送"}).click();
    await working.getByText("正在生成回答").waitFor();
    await typing.locator("strong").waitFor();
    await panel.locator("textarea").fill("下一条草稿");
    await panel.getByRole("button",{name:"停止生成"}).click();
    await panel.getByRole("button", {name:"发送", exact:true}).waitFor();
    await working.waitFor({state:"hidden"});
    assert.equal(await panel.locator("textarea").inputValue(),"下一条草稿");
    assert.equal(await panel.getByText("停止本次请求",{exact:true}).count(),1);
    assert.equal(await panel.locator(".nav-answer").count(),3);
    await send("以后优先看 WER");
    await panel.getByText(/仅支持页面快捷操作/).waitFor();
    assert.equal(await panel.locator("textarea").count(),0);
    await shortcut.click();
    await panel.getByText(/当前工作区共有 2 名成员/).nth(1).waitFor();
    assert.deepEqual(requests.map(r=>r.allow_model),[true,true,true,true,true,false]);
    assert.equal(requests[5].quick.key,"acl.matrix");
    assert.equal(requests[1].language,"zh-CN");
    assert.equal(requests[1].page.page,"acl");
    assert.equal(requests[1].page.focus.view,"matrix");
    assert.equal(await panel.getByText("本地检索").count(),0);
  } else if (task === "zoom") {
    await open();
    assert.deepEqual(
      await page.evaluate(() => [outerWidth, innerWidth, devicePixelRatio, visualViewport.scale]),
      [1440, 720, 2, 1],
    );
    const checkControls = async (send, close) => {
      const input = panel.locator("textarea");
      await input.fill("这是未发送的草稿 Long draft ".repeat(60));
      for (const el of [
        input,
        panel.getByRole("button", { name: send, exact: true }),
        panel.getByRole("button", { name: close, exact: true }),
      ]) {
        await el.waitFor();
        await page.waitForFunction(
          (node) => {
            const b = node.getBoundingClientRect();
            return (
              b.top >= 0 &&
              b.left >= 0 &&
              b.right <= innerWidth + 1 &&
              b.bottom <= innerHeight + 1 &&
              node.contains(document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2))
            );
          },
          await el.elementHandle(),
        );
      }
      if (process.env.NAV_SCREENSHOTS) {
        const cdp = await context.newCDPSession(page);
        const shot = await cdp.send("Page.captureScreenshot", { format: "png", fromSurface: false });
        const file = path.join(process.env.NAV_SCREENSHOTS, send === "Send" ? "zoom-en.png" : "zoom-zh.png");
        fs.writeFileSync(file, Buffer.from(shot.data, "base64"));
        await cdp.detach();
      }
      await panel.getByRole("button", { name: close, exact: true }).click();
    };
    await checkControls("发送", "收起");
    await page.evaluate(() => localStorage.setItem("cedar.locale", "en"));
    await page.reload();
    await open();
    await checkControls("Send", "Close");
  } else if (task === "unassigned") {
    await page.getByText("尚未加入任何工作区", { exact: true }).first().waitFor();
    await page.keyboard.press("Control+k");
    assert.equal(await page.locator(".cedar-nav").count(), 0);
    assert.equal(await page.getByRole("button", { name: "CEDAR Navigator" }).count(), 0);
  } else if (task === "platform") {
    await page.locator('a[href="/admin"]').click();
    assert.equal(await page.locator('a[href="/acl"]').count(), 0);
    const posted = [];
    page.on("request", (r) => {
      if (r.url().includes("/navigator/") && r.method() !== "GET") posted.push(r.url());
    });
    for (const name of ["工作区管理", "用户管理"]) {
      await open();
      await panel.locator(".nav-actions").getByText(name, { exact: true }).click();
      await page.getByRole("tab", { name, selected: true }).waitFor();
      await panel.waitFor({ state: "hidden" });
    }
    assert.deepEqual(posted, []);
    for (const path of ["/oauth/grants", "/oauth/consent/00000000-0000-0000-0000-000000000000"]) {
      await page.goto(root + path);
      await page.locator("h1").first().waitFor();
      await page.keyboard.press("Control+k");
      assert.equal(await page.locator(".cedar-nav, .cedar-nav-trigger").count(), 0);
    }
    assert.deepEqual(posted, []);
  } else if (task === "exporter") {
    await page.locator(".cedar-nav-trigger").waitFor();
    assert.equal(await page.locator('a[href="/acl"],a[href="/admin"]').count(), 0);
    await open();
    await send("训练导出");
    await panel.locator("article").last().locator('button[title$="#exports.home"]').click();
    await page.waitForURL(root + "/exports");
  } else if (task === "controlled") {
    await page.getByRole("button", { name: "CEDAR Navigator", exact: true }).waitFor();
    await page.goto(root + "/datasets?datasetId=" + attempt);
    await open();
    await send("冻结数据集");
    const form = panel.getByRole("region", { name: "冻结数据集", exact: true }).last();
    const target = form.getByRole("combobox", { name: "目标" });
    await choose(target, attempt);
    await choose(form.getByRole("combobox", { name: "用途" }), "test");
    await form.getByRole("button", { name: "预览操作" }).click();
    await form.getByText(/冻结样本数/).waitFor();
    await form.getByText(/仅限本地隔离验收/).waitFor();
    const panelGrip = panel.getByRole("separator", { name: "面板高度" });
    await panelGrip.press("Home");
    await panelGrip.press("End");
    await form.getByRole("button", { name: "确认执行" }).waitFor();
    if (process.env.NAV_SCREENSHOTS)
      await page.screenshot({ path: process.env.NAV_SCREENSHOTS + "/freeze.png" });
    await form.getByRole("button", { name: "取消操作" }).click();
    await form.getByText("已取消", { exact: true }).waitFor();
    await send("冻结数据集");
    await choose(form.getByRole("combobox", { name: "目标" }), attempt);
    await choose(form.getByRole("combobox", { name: "用途" }), "test");
    await form.getByRole("button", { name: "预览操作" }).click();
    await form.getByRole("button", { name: "确认执行" }).click();
    await form.getByText(/操作回执/).waitFor();
    assert.equal(await form.getByRole("button", { name: "确认执行" }).count(), 0);
    await choose(panel.getByRole("combobox", { name: "本页操作" }), "datasets.edit");
    const edit = panel.getByRole("region", { name: "编辑数据集", exact: true }).last();
    await choose(edit.getByRole("combobox", { name: "目标" }), attempt);
    await edit.getByLabel("说明", { exact: true }).fill("Navigator local edit");
    await edit.getByRole("button", { name: "预览操作" }).click();
    await edit.getByText(/Navigator local edit/).waitFor();
    await edit.getByRole("button", { name: "修改参数" }).click();
    assert.equal(await edit.getByLabel("说明", { exact: true }).inputValue(), "Navigator local edit");
    await edit.getByRole("button", { name: "预览操作" }).click();
    await edit.getByRole("button", { name: "确认执行" }).click();
    await edit.getByText(/操作回执/).waitFor();
    await edit.getByRole("button", { name: /^打开/ }).waitFor();
    await page.goto(root + "/projects");
    await open();
    await choose(panel.getByRole("combobox", { name: "本页操作" }), "projects.export");
    const exportForm = panel.getByRole("region", { name: "创建项目导出", exact: true }).last();
    await choose(exportForm.getByRole("combobox", { name: "目标" }), second);
    await exportForm.getByRole("button", { name: "预览操作" }).click();
    await exportForm.getByText(/受影响数量/).waitFor();
    const receipt = page.waitForResponse(
      (r) => r.url().endsWith("/confirm") && r.request().method() === "POST",
    );
    await exportForm.getByRole("button", { name: "确认执行" }).click();
    const queued = await (await receipt).json();
    assert.equal(queued.state, "succeeded");
    assert.ok(queued.labels.job_id);
    await exportForm.getByRole("button", { name: /查看作业/ }).click();
    await page.locator("#nav-target-" + queued.labels.job_id).waitFor();
    await verifyId(queued.labels.job_id);
    await page.locator("#nav-target-" + queued.labels.job_id).waitFor();
    await page.getByLabel("Close timeline").click();
    assert.ok(queued.resource_id && queued.resource_id !== queued.labels.job_id);
    await page.goto(root + "/projects?projectId=" + second);
    await page.getByText("导出与回归 (Export)", { exact: true }).first().click();
    const exportNumber = await verifyId(queued.resource_id);
    const taskFilter = page.getByLabel("导出任务编号");
    await taskFilter.fill("#9007199254740991");
    await page.getByText("没有匹配该编号的导出任务。").waitFor();
    await taskFilter.fill(exportNumber);
    await recordId(queued.resource_id).waitFor();
  } else if (task === "actions") {
    await open();
    await send("先创建标注项目，然后创建数据集，然后发起评估");
    for (const name of ["创建标注项目", "创建数据集", "发起评估"]) {
      if (name !== "创建标注项目")
        await panel.getByRole("button", { name: "下一步 · " + name, exact: true }).click();
      const form = panel.getByRole("region", { name, exact: true }).last();
      if (name !== "发起评估") await form.getByLabel("名称").fill("Browser " + name);
      if (name === "创建数据集") {
        await choose(form.getByRole("combobox", { name: "目录", exact: true }));
        await choose(form.getByRole("combobox", { name: "模板", exact: true }));
        await form.getByLabel("名称").fill("  ");
        await form.getByText("预览操作").click();
        await panel.getByText(/本步参数未通过校验/).waitFor();
        await panel.getByText("创建成功", { exact: true }).first().waitFor();
        await form.getByLabel("名称").fill("Browser " + name);
      }
      if (name === "发起评估") {
        await pickEvaluation(form);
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
    const hold = new Promise((resolve) => {
      release = resolve;
    });
    let intercepted;
    const posted = new Promise((resolve) => {
      intercepted = resolve;
    });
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
    await panel.getByText("Email is unavailable.", { exact: true }).waitFor();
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
    const template = attempt;
    await page.locator(".cedar-nav-trigger").waitFor();
    // A failed list load is distinct from a verified empty workspace.
    const registry = "**/api/workspaces/*/runners";
    await page.route(registry, (route) =>
      route.fulfill({ status: 503, json: { code: "unavailable", message: "Registry load failed" } }),
    );
    await page.goto(root + "/runners");
    await page.getByText("Registry load failed", { exact: true }).waitFor();
    await open();
    const question = "现在有几个 runner";
    const denied = page.waitForResponse(
      (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
    );
    await panel.locator("textarea").fill(question);
    await panel.getByRole("button", { name: "发送" }).click();
    assert.equal((await denied).status(), 404);
    await panel.getByText(/当前列表无法核实/).waitFor();
    assert.equal(await panel.locator("textarea").inputValue(), question);
    assert.equal(await panel.getByText(/共有 0 个Runner/).count(), 0);
    await page.unroute(registry);
    await page.goto(root + "/runners");
    const trigger = page.getByRole("button", { name: "CEDAR Navigator", exact: true });
    const capture = async (name) => {
      if (process.env.NAV_SCREENSHOTS)
        await page.screenshot({ path: process.env.NAV_SCREENSHOTS + "/" + name + ".png" });
    };
    await trigger.waitFor();
    await page.locator("main").getByText("Acceptance runner", { exact: true }).first().waitFor();
    await capture("closed");
    assert.ok((await trigger.boundingBox()).x > 1300);
    await open();
    const bar = panel.locator(".nav-actions");
    await bar.getByText("Runner 数量").waitFor();
    assert.equal(await bar.getByText("创建项目").count(), 0);
    await send("现在有几个 runner");
    await panel.getByText(/当前工作区共有 1 个Runner/).waitFor();
    const grip = panel.getByRole("separator", { name: "面板高度" });
    await capture("runner");
    const sends = [];
    const trackSend = (req) => {
      if (req.method() === "POST" && req.url().endsWith("/messages")) sends.push(req.url());
    };
    page.on("request", trackSend);
    const drag = await grip.boundingBox();
    await page.mouse.move(drag.x + 20, drag.y + 3);
    await page.mouse.down();
    await page.mouse.move(drag.x + 20, drag.y + 103);
    await page.mouse.up();
    assert.equal((await panel.boundingBox()).height, 575);
    await capture("custom");
    await panel.getByTitle("向左展开").click();
    const expandedPanel = await panel.boundingBox();
    assert.ok(expandedPanel.width > 400);
    assert.equal(expandedPanel.x + expandedPanel.width, 1440);
    assert.equal(expandedPanel.height, 575);
    const mainBox = await page.locator("main[data-cedar-page]").boundingBox();
    assert.equal(mainBox.x + mainBox.width, expandedPanel.x);
    await panel.getByTitle("还原宽度").click();
    assert.equal((await panel.boundingBox()).width, 400);
    const widthGrip = panel.getByRole("separator", { name: "面板宽度" });
    const widthDrag = await widthGrip.boundingBox();
    await page.mouse.move(widthDrag.x + 6, widthDrag.y + 50);
    await page.mouse.down();
    await page.mouse.move(widthDrag.x - 94, widthDrag.y + 50);
    await page.mouse.up();
    assert.equal((await panel.boundingBox()).width, 500);
    await panel.getByTitle("向左展开").click();
    await panel.getByTitle("还原宽度").click();
    assert.equal((await panel.boundingBox()).width, 500);
    await page.mouse.move(widthDrag.x - 94, widthDrag.y + 50);
    await page.mouse.down();
    await page.mouse.move(widthDrag.x + 6, widthDrag.y + 50);
    await page.mouse.up();
    assert.equal((await panel.boundingBox()).width, 400);
    await grip.dblclick();
    assert.equal((await panel.boundingBox()).height, 900);
    await grip.dblclick();
    assert.equal((await panel.boundingBox()).height, 575);
    await page.keyboard.press("Escape");
    await panel.waitFor({ state: "hidden" });
    await open();
    assert.equal((await panel.boundingBox()).height, 575);
    const secondDrag = await grip.boundingBox();
    await page.mouse.move(secondDrag.x + 30, secondDrag.y + 5);
    await page.mouse.down();
    await page.mouse.move(secondDrag.x + 30, secondDrag.y + 95);
    await page.keyboard.press("Escape");
    await page.mouse.up();
    assert.equal((await panel.boundingBox()).height, 575);
    const cdp = await context.newCDPSession(page);
    await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: true });
    const touch = async (type, dy) =>
      cdp.send("Input.dispatchTouchEvent", {
        type,
        touchPoints: type === "touchEnd" ? [] : [{ x: secondDrag.x + 60, y: secondDrag.y + 5 + dy }],
      });
    await touch("touchStart", 0);
    await touch("touchMove", 100);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchCancel", touchPoints: [] });
    assert.equal((await panel.boundingBox()).height, 575);
    await touch("touchStart", 0);
    await touch("touchMove", 70);
    await touch("touchEnd", 70);
    await page.waitForFunction(
      () => document.querySelector(".cedar-nav").getBoundingClientRect().height < 575,
    );
    for (const isTouch of [true, false]) {
      await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: isTouch });
      for (const [y, bound] of [
        [899, "min"],
        [0, "max"],
      ]) {
        const start = await grip.boundingBox();
        const x = start.x + 36;
        if (isTouch) {
          const dispatch = (type, py) =>
            cdp.send("Input.dispatchTouchEvent", {
              type,
              touchPoints: type === "touchEnd" ? [] : [{ x, y: py }],
            });
          await dispatch("touchStart", start.y + 4);
          await dispatch("touchMove", y);
          await dispatch("touchEnd", y);
        } else {
          await page.mouse.move(x, start.y + 4);
          await page.mouse.down();
          await page.mouse.move(x, y);
          await page.mouse.up();
        }
        await page.waitForFunction((b) => {
          const el = document.querySelector('.cedar-nav [aria-label="面板高度"]');
          return el.getAttribute("aria-valuenow") === el.getAttribute("aria-value" + b);
        }, bound);
      }
    }
    // Pinch zoom exercises the visual viewport. Browser menu zoom is a separate check.
    await cdp.send("Emulation.setPageScaleFactor", { pageScaleFactor: 2 });
    await page.waitForFunction(
      () =>
        visualViewport.scale === 2 &&
        document.querySelector(".cedar-nav").getBoundingClientRect().height <= visualViewport.height,
    );
    await cdp.send("Emulation.setPageScaleFactor", { pageScaleFactor: 1 });
    await page.waitForFunction(
      () =>
        visualViewport.scale === 1 &&
        document.querySelector(".cedar-nav").getBoundingClientRect().height === 900,
    );
    await grip.press("End");
    await capture("full");
    assert.equal((await panel.boundingBox()).height, 900);
    assert.equal(await grip.getAttribute("aria-valuenow"), await grip.getAttribute("aria-valuemax"));
    assert.ok(await grip.evaluate((el) => el === document.activeElement));
    await grip.press("Home");
    assert.equal((await panel.boundingBox()).height, 360);
    await panel.getByTitle("重置尺寸").click();
    const textarea = panel.locator("textarea");
    await textarea.fill("保留草稿");
    const before = (await textarea.boundingBox()).height;
    const inputGrip = panel.getByRole("separator", { name: "输入区高度" });
    await inputGrip.press("End");
    assert.equal(
      await inputGrip.getAttribute("aria-valuenow"),
      await inputGrip.getAttribute("aria-valuemax"),
    );
    await inputGrip.press("Home");
    assert.equal(await inputGrip.getAttribute("aria-valuenow"), "44");
    await inputGrip.press("ArrowUp");
    await inputGrip.press("ArrowUp");
    assert.ok(await inputGrip.evaluate((el) => el === document.activeElement));
    assert.equal(sends.length, 0);
    assert.ok((await textarea.boundingBox()).height > before);
    await capture("input");
    // Hold a capability response while the user detaches and reattaches the view.
    const modelsTab = page.getByRole("tab", { name: /模型版本库/ });
    const association = panel.getByRole("checkbox", { name: "关联当前视图" });
    let releasePage, resolveStarted;
    const start = new Promise((done) => {
      resolveStarted = done;
    });
    const hold = new Promise((done) => {
      releasePage = done;
    });
    const capRoute = "**/navigator/capabilities/resolve";
    await page.route(capRoute, async (route) => {
      if (route.request().postDataJSON().page.focus?.view !== "models") return route.continue();
      const response = await route.fetch();
      resolveStarted();
      await hold;
      await route.fulfill({ response }).catch(() => {
        /* Aborted when detached */
      });
    });
    await modelsTab.click();
    await start;
    await association.uncheck();
    await bar.getByText("Runner 数量").waitFor();
    releasePage();
    await page.unroute(capRoute);
    assert.equal(await bar.getByText("模型数量").count(), 0);
    await association.check();
    const countModels = bar.getByText("模型数量");
    await countModels.waitFor();
    let releaseQuery, queryStarted;
    const posted = new Promise((done) => {
      queryStarted = done;
    });
    const pending = new Promise((done) => {
      releaseQuery = done;
    });
    const messageRoute = "**/navigator/conversations/*/messages";
    await page.route(messageRoute, async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      const body = route.request().postDataJSON();
      assert.equal(body.quick.key, "model.count");
      assert.equal(body.page.focus.view, "models");
      assert.ok(!body.allow_model);
      queryStarted();
      await pending;
      await route.continue();
    });
    await countModels.evaluate((button) => {
      button.click();
      button.click();
    });
    await posted;
    await grip.press("End");
    await inputGrip.press("ArrowDown");
    await page.setViewportSize({ width: 1024, height: 768 });
    assert.equal(await textarea.inputValue(), "保留草稿");
    assert.equal(sends.length, 1);
    releaseQuery();
    await panel.getByText(/当前工作区共有 1 个模型/).waitFor();
    await page.unroute(messageRoute);
    await page.setViewportSize({ width: 1440, height: 900 });
    await panel.getByTitle("重置尺寸").click();
    assert.equal(await textarea.inputValue(), "保留草稿");
    await capture("models");
    for (const [width, height] of [
      [1024, 768],
      [390, 844],
      [844, 390],
      [720, 450],
      [1440, 900],
    ]) {
      await page.setViewportSize({ width, height });
      await page.waitForFunction(
        () => document.querySelector(".cedar-nav").getBoundingClientRect().height <= window.innerHeight,
      );
      await panel.getByRole("button", { name: "发送" }).scrollIntoViewIfNeeded();
      assert.equal(await textarea.inputValue(), "保留草稿");
      await capture("w" + width);
      if (width === 390) {
        await textarea.focus();
        // Simulate a keyboard that pans the layout viewport and leaves 412 CSS px visible.
        await page.evaluate(() => {
          Object.defineProperties(visualViewport, {
            height: { configurable: true, value: 412 },
            offsetTop: { configurable: true, value: 36 },
          });
          visualViewport.dispatchEvent(new Event("resize"));
        });
        await page.waitForFunction(
          () => document.querySelector(".cedar-nav").getBoundingClientRect().top === 36,
        );
        for (const control of [textarea, panel.getByRole("button", { name: "发送" })]) {
          const box = await control.boundingBox();
          assert.ok(box.y >= 36 && box.y + box.height <= 448);
        }
        await page.waitForFunction(() => {
          const box = document.querySelector(".cedar-nav .overflow-y-auto");
          return box && box.scrollHeight - box.scrollTop - box.clientHeight < 8;
        });
        const latest = await panel.locator("article").last().boundingBox();
        const visible = await panel.locator(".nav-transcript").boundingBox();
        assert.ok(latest.y >= visible.y && latest.y + latest.height <= visible.y + visible.height + 1);
        await capture("keyboard");
        await page.evaluate(() => {
          delete visualViewport.height;
          delete visualViewport.offsetTop;
          visualViewport.dispatchEvent(new Event("resize"));
        });
      }
    }
    assert.equal(sends.length, 1);
    page.off("request", trackSend);
    // Keep the panel, conversation and unsent draft alive across real sidebar clicks.
    const mainView = page.locator("main");
    const checkOrder = async (...labels) => {
      await bar.getByText(labels.at(-1), { exact: false }).waitFor();
      assert.deepEqual(
        (await bar.locator("button").allTextContents()).map((t) => t.replace(/^(?:指南 · |\+ )/, "")),
        labels,
      );
      assert.equal(await textarea.inputValue(), "保留草稿");
    };
    const readHere = async (key, expectedVersion) => {
      const reply = page.waitForResponse(
        (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
      );
      await bar.locator("button").first().click();
      const response = await reply;
      assert.equal(response.status(), 200);
      assert.equal(response.url(), sends[0]);
      const body = response.request().postDataJSON();
      assert.equal(body.quick.key, key);
      if (expectedVersion !== undefined) {
        assert.equal(body.page.version_id ?? null, expectedVersion);
        assert.equal(body.page.focus.object_id, reserved);
      }
      assert.equal(await textarea.inputValue(), "保留草稿");
      return body.page;
    };
    await checkOrder("模型数量", "模型版本", "注册模型");
    await page.getByRole("tab", { name: /Argo Runners/ }).click();
    await checkOrder("Runner 数量", "已发布版本", "新建 Runner");
    assert.equal((await readHere("runner.count")).focus.view, "runners");
    page.on("request", trackSend);
    const beforeCanvas = sends.length;
    await mainView.getByRole("button", { name: "查看 DAG", exact: true }).first().click();
    await checkOrder("检查依赖", "兼容模板", "版本差异");
    await bar.getByText("检查依赖").click();
    await mainView.getByText(/画布共 .*个节点/).waitFor();
    await open();
    await bar.getByText("版本差异").click();
    await mainView.getByText(/节点新增 0、移除 0/).waitFor();
    page.off("request", trackSend);
    assert.equal(sends.length, beforeCanvas);
    await mainView.getByText("返回 Runners", { exact: true }).click();
    await open();
    await checkOrder("Runner 数量", "已发布版本", "新建 Runner");
    await page.locator('a[href="/projects"]').click();
    const projectNumber = await verifyId(project);
    const filter = page.getByPlaceholder("搜索项目名称或编号...");
    await filter.fill("#9007199254740991");
    await recordId(project).waitFor({state:"hidden"});
    await filter.fill(projectNumber);
    await recordId(project).waitFor();
    await filter.clear();
    await mainView
      .getByText(/ASR Proj/)
      .first()
      .click();
    await checkOrder("当前项目进度", "批次进度", "新建批次");
    // Deliver A only after the user has opened B. Verify both the card and the next lookup.
    const otherProject = oldJob;
    let releaseAnswer, aRequested;
    const aSent = new Promise((resolve) => {
      aRequested = resolve;
    });
    const gateA = new Promise((resolve) => {
      releaseAnswer = resolve;
    });
    await page.route(messageRoute, async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      const response = await route.fetch();
      aRequested();
      await gateA;
      await route.fulfill({ response });
    });
    const firstRead = readHere("project.overview");
    await aSent;
    await mainView.getByRole("button", { name: "返回项目列表" }).click();
    await mainView.getByText("Empty project B", { exact: true }).first().click();
    await mainView.getByRole("heading", { name: "Empty project B" }).waitFor();
    releaseAnswer();
    assert.equal((await firstRead).focus.project_id, project);
    await page.unroute(messageRoute);
    const previousProject = panel.locator("article").filter({ hasText: "已通过 2/3" });
    await previousProject
      .getByText(/ASR Proj/)
      .first()
      .waitFor();
    await checkOrder("当前项目进度", "批次进度", "新建批次");
    assert.equal((await readHere("project.overview")).focus.project_id, otherProject);
    const secondProject = panel.locator("article").filter({ hasText: "暂无样本" });
    await secondProject
      .getByText(/Empty project B/)
      .first()
      .waitFor();
    assert.equal(await previousProject.getByText(/Empty project B/).count(), 0);
    assert.equal(await secondProject.getByText(/ASR Proj/).count(), 0);
    // An earlier message should remain in view during resize and on reopen.
    await grip.press("Home");
    const transcript = panel.locator(".nav-transcript");
    const readingPosition = await transcript.evaluate(async (el) => {
      el.scrollTop = 40;
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return el.scrollTop;
    });
    assert.equal(readingPosition, 40);
    await inputGrip.press("Home");
    await grip.press("ArrowUp");
    await page.keyboard.press("Escape");
    await panel.waitFor({ state: "hidden" });
    await open();
    await checkOrder("当前项目进度", "批次进度", "新建批次");
    assert.equal(await transcript.evaluate((el) => el.scrollTop), readingPosition);
    await panel.getByTitle("重置尺寸").click();
    await page.locator('a[href="/datasets"]').click();
    await mainView.getByText("ASR Benchmarks", { exact: true }).first().click();
    const datasetNumber = await verifyId(reserved);
    const datasetSearch = page.getByPlaceholder("搜索数据集名称或编号...");
    await datasetSearch.fill("#9007199254740991");
    await mainView.getByText("未找到匹配的数据集。").waitFor();
    await datasetSearch.fill(datasetNumber);
    await mainView.getByText("Speech Benchmark", { exact: true }).first().waitFor();
    await datasetSearch.clear();
    await mainView.getByText("Speech Benchmark", { exact: true }).first().click();
    await mainView.getByText(/工作区草稿 ·/).click();
    await checkOrder("数据集概况", "样本列表", "冻结数据集");
    await readHere("dataset.summary", null);
    for (const [purpose, last, target] of [
      ["TRAIN", "创建导出", second],
      ["TEST", "发起评估", version],
    ]) {
      await mainView.getByText(purpose, { exact: true }).first().click();
      await checkOrder("版本详情", "版本血缘", last);
      await readHere("version.details", target);
    }
    await mainView.getByText(/工作区草稿 ·/).click();
    await checkOrder("数据集概况", "样本列表", "冻结数据集");
    await readHere("dataset.summary", null);

    await page.goto(root + "/templates");
    await mainView.getByRole("button", { name: "拖拽新建模板" }).click();
    const draftName = mainView.getByPlaceholder(/输入模板名称/);
    const designRequests = [];
    page.on("request", (r) => {
      if (r.url().includes("/navigator/")) designRequests.push(r.postData() ?? "");
    });
    await draftName.fill("private-unsaved-name");
    await open();
    await bar.getByText("检查字段", { exact: true }).click();
    await mainView.getByText(/当前画布共/).waitFor();
    assert.equal(await draftName.inputValue(), "private-unsaved-name");
    assert.ok(designRequests.every((body) => !body.includes("private-unsaved-name")));
    await page.goto(root + "/templates?templateId=" + template);
    const mainTemplate = page.locator("main");
    await mainTemplate.getByRole("button", { name: /前后端同路径校验/ }).click();
    await open();
    const check = bar.getByText("校验当前样本", { exact: true });
    await check.waitFor();
    const validationInput = mainTemplate.locator("input").first();
    await validationInput.fill("private-sample");
    const requests = [];
    const monitor = (r) => {
      if (r.url().includes("/navigator/")) requests.push(r.postData() ?? "");
    };
    page.on("request", monitor);
    const validation = page.waitForResponse((r) => r.url().endsWith("/validate-sample"));
    await check.click();
    const checked = await validation;
    assert.ok(checked.ok());
    const actual = new URL(checked.url()).pathname;
    assert.ok(actual.includes("/templates/" + template + "/versions/"));
    assert.ok(checked.request().postData().includes("private-sample"));
    assert.equal(writes.pop(), actual);
    await mainTemplate
      .getByText(/后端 API 校验 \(apiIssues|前后端校验全部通过/)
      .first()
      .waitFor();
    await open();
    await mainTemplate.getByRole("button", { name: /版本历史/ }).click();
    await check.waitFor({ state: "hidden" });
    assert.ok(requests.every((r) => !r.includes("private-sample")));
    page.off("request", monitor);
    await page.goto(root + "/projects");
    await page
      .locator("main")
      .getByText(/ASR Proj/)
      .first()
      .click();
    await open();
    await bar.getByText("当前项目进度").waitFor();
    await send("当前项目进展如何");
    await panel.getByText(/已通过 .*完成率/).waitFor();
    await capture("project");
    let inspectPath;
    const inspectCurrent = async () => {
      const pending = page.waitForResponse(
        (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
      );
      await bar.getByText("批次进度").click();
      const response = await pending;
      const focus = response.request().postDataJSON().page.focus;
      const target = new URL(inspectPath, root);
      assert.equal(focus.annotation_id, target.searchParams.get("attemptId"));
      assert.equal(focus.project_id, target.searchParams.get("projectId"));
      assert.ok(focus.batch_id && focus.step_id);
      assert.ok((await response.json()).answer.text.includes("共 1 个批次"));
    };
    for (const [name, action] of [
      [/任务与数据/, "筛选统计"],
      [/效率指标/, "工时与提交"],
      [/导出与回归/, "项目导出记录"],
      [/步骤分配/, "步骤分配"],
    ]) {
      await page.locator("main").getByRole("button", { name }).first().click();
      await bar.getByText(action).waitFor();
      const ready = page.waitForResponse(
        (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
      );
      if (action === "步骤分配") await bar.getByText(action, { exact: true }).click();
      else await bar.getByText("当前项目进度").click();
      const evidence = (await (await ready).json()).answer;
      assert.ok(evidence.text.includes(action === "步骤分配" ? "标注员" : "已通过 2/3"));
      assert.equal(evidence.evidence.resources[0].label, "ASR Proj");
      if (action === "筛选统计") {
        const inspect = page.locator("main").getByRole("button", { name: "Read-only inspect task" }).first();
        inspectPath = await inspect
          .locator("..")
          .locator("a[href*='attemptId']")
          .first()
          .getAttribute("href");
        await inspect.click();
        const back = page.getByRole("button", { name: "返回任务与数据" });
        await back.waitFor();
        await inspectCurrent();
        await back.click();
      }
    }
    await page
      .locator("main")
      .getByRole("button", { name: /返回项目列表/ })
      .click();
    await bar.getByText("查找项目").waitFor();
    assert.equal(await bar.getByText("当前项目进度").count(), 0);
    await send("刚才的项目进度");
    await panel
      .locator("article")
      .last()
      .getByText(/已通过 2\/3/)
      .waitFor();
    await page.keyboard.press("Escape");
    await page.goto(new URL(inspectPath, root).href);
    await page.getByRole("button", { name: "返回任务与数据" }).waitFor();
    await open();
    await inspectCurrent();
    await send("当前项目进展如何");
    await panel
      .locator("article")
      .last()
      .getByText(/已通过 2\/3/)
      .waitFor();
    await page.goto(root + "/acl");
    await open();
    assert.equal(await page.locator('a[href="/admin"]').count(), 0);
    for (const [tab, label, view] of [
      ["成员与模块权限矩阵", "成员统计", "matrix"],
      ["人员组管理", "组与项目", "groups"],
      ["数据集目录继承 ACL", "可见目录", "folders"],
    ]) {
      await page.getByRole("tab", { name: tab }).click();
      const answered = page.waitForResponse(
        (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
      );
      await bar.getByText(label, { exact: true }).click();
      const result = await answered;
      assert.equal(result.status(), 200);
      const parsed = result.request().postDataJSON();
      assert.equal(parsed.page.focus.view, view);
      assert.equal(parsed.page.page, "acl");
      if (view !== "folders") assert.ok(parsed.page.focus.window.bound);
      const response = await result.json();
      assert.equal(response.state, "completed");
      assert.ok(!response.answer.text.includes("unassigned"));
    }
    await page.getByRole("tab", { name: "成员与模块权限矩阵" }).click();
    await mainView.getByPlaceholder(/按用户名搜索成员/).fill("alice");
    await mainView.getByText("alice", { exact: true }).first().waitFor();
    await send("本页第1行");
    await panel
      .locator("article")
      .last()
      .locator("ol > li:first-child").filter({ hasText: /^alice/ })
      .waitFor();
    await page.goto(root + "/cli");
    await open();
    await bar.getByText("认证与工作区").click();
    await page.getByRole("tab", { name: "认证与工作区", selected: true }).waitFor();
    await page.goto(root + "/tasks");
    const catalog = JSON.parse(fs.readFileSync("apps/api/services/navigator/catalog.yaml", "utf8"));
    // Test independent guide lookups in short threads. Long-history replay
    // is exercised separately with pinned attempts and the second result.
    for (const [index, { id }] of catalog.entries()) {
      await open();
      if (index % 8 === 0) await panel.getByRole("button", { name: "新对话", exact: true }).click();
      await panel.locator("textarea").waitFor();
      await send("guide " + id);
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
    assert.equal(catalog.length, 66);
    await page.evaluate(() => localStorage.setItem("cedar.locale", "en"));
    await page.reload();
    await open();
    await panel.getByPlaceholder("Ask CEDAR…").waitFor();
    await panel.getByRole("button", { name: "History" }).waitFor();
    assert.equal((await panel.boundingBox()).width, 400);
    const sidebar = page.getByRole("button", { name: "Collapse sidebar" });
    if (await sidebar.isVisible()) await sidebar.click();
    await page.getByRole("button", { name: "Expand sidebar" }).waitFor();
    const longDraft = "Draft with long content ".repeat(64);
    await panel.locator("textarea").fill(longDraft);
    for (const [width, height] of [
      [1440, 900],
      [1024, 768],
      [390, 844],
      [844, 390],
    ]) {
      await page.setViewportSize({ width, height });
      for (const name of ["Close", "Send"]) {
        const btn = panel.getByRole("button", { name, exact: true });
        await btn.click({ trial: true });
        const b = await btn.boundingBox();
        assert.ok(b.x >= 0 && b.y >= 0 && b.y + b.height <= height + 1 && b.x + b.width <= width + 1);
      }
      assert.equal(await panel.locator("textarea").inputValue(), longDraft);
      await capture("en-" + width);
    }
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
    await panel.getByRole("button", { name: /^发起评估/ }).click();
    assert.equal((await blocked).status(), 200);
    assert.equal(page.url(), origin);
    assert.equal(await panel.locator("textarea").inputValue(), "尚未发送的草稿");
    assert.ok(await panel.locator("textarea").evaluate((element) => element === document.activeElement));
    await panel.getByRole("button", { name: /^发起评估/ }).click();
    await page.waitForURL("**/evaluations");
    await page.keyboard.press("Control+k");
    await panel.getByRole("button", { name: /^发起评估/ }).waitFor();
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
    const inlineReport = panel.locator("article").last();
    await inlineReport.getByRole("button", {name: "下载评估报告", exact:true}).click();
    const reportCard = inlineReport.getByRole("region", {name: "下载评估报告"});
    await reportCard.getByLabel("文件").selectOption("json");
    const jsonFile = page.waitForEvent("download");
    await reportCard.getByRole("button", {name:"下载", exact:true}).click();
    const data = JSON.parse(fs.readFileSync(await (await jsonFile).path(), "utf-8"));
    assert.equal(data.run_id, task);
    assert.equal(data.attempt_number, 1);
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
    const diagnosis = panel.locator("article").filter({ hasText: /第 2 次执行状态.*12 条预测/ });
    await diagnosis.getByText("查看快照").click();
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
    const linked = (await followUp).postDataJSON().page;
    assert.deepEqual(linked, {
      page: "datasets",
      version_id: version,
      schema_version: 2,
      revision: linked.revision,
      focus: { view: "dataset", object_id: linked.focus.object_id },
    });
    assert.match(linked.revision, /^[a-f0-9-]{36}$/);
    assert.match(linked.focus.object_id, /^[a-f0-9-]{36}$/);
    await panel.getByText(/创建任务时记录的模型是 Acceptance model/).waitFor();
    await panel.getByLabel("历史对话").click();
    await panel.getByRole("button", { name: /^发起评估/ }).click();
    await panel.getByRole("button", { name: /^发起评估/ }).waitFor();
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
    await page.waitForURL("**/tasks?taskId=" + reserved);
    await verifyId(reserved);
    await page.goBack();
    await page.locator("#queue-" + project).waitFor();
    await page.goForward();
    await page.locator("#queue-" + reserved).waitFor();
    await open();
    await send("异步任务 " + jobNumber);
    await panel
      .locator("article")
      .last()
      .getByRole("button", { name: new RegExp(jobNumber.slice(1) + "\\b") })
      .click();
    await page.getByLabel("Close timeline").waitFor();
    await page.locator("#nav-target-" + oldJob).waitFor();
    assert.equal(await verifyId(oldJob), jobNumber.slice(1));
    await page.keyboard.press("Control+k");
    await panel.getByRole("button", { name: "返回作业" }).waitFor();
    const selectedJob = page.waitForResponse(
      (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
    );
    await panel.locator(".nav-actions").getByText("当前作业", { exact: true }).click();
    const selected = await selectedJob;
    assert.equal(selected.request().postDataJSON().page.focus.object_id, oldJob);
    assert.equal(selected.status(), 200);
    assert.ok(JSON.stringify(await selected.json()).includes(oldJob));
    await panel.getByRole("button", { name: "返回作业" }).click();
    await page.locator("#nav-target-" + oldJob).waitFor();
    await page.getByLabel("Close timeline").click();
    await open();
    // The settings page does not invent a proposal.
    await panel.getByRole("button", {name:"管理记忆", exact:true}).click();
    await panel.getByRole("switch", {name:"长期记忆"}).waitFor();
    assert.equal(await panel.getByRole("combobox").count(), 0);
    await panel.getByRole("button", {name:"← 返回", exact:true}).click();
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
  await closer?.close();
  if (profile) fs.rmSync(profile, { recursive: true, force: true });
}
