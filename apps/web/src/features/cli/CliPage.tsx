import { useState } from "react";
import type { Locale } from "../../core/enums";

const labels: Record<
  Locale,
  {
    title: string;
    intro: string;
    download: string;
    requirements: string;
    platform: string;
    guide: string;
    step: string;
    copy: string;
    copied: string;
    manual: string;
    result: string;
    reference: string;
    health: string;
    url: string;
    help: string;
    options: string;
  }
> = {
  en: {
    title: "Command-line client",
    intro: "Check your CEDAR deployment from a terminal or script.",
    download: "Download CLI",
    requirements: "Python 3.12 or 3.13 · Standard library only",
    platform: "Command examples for",
    guide: "Quick start",
    step: "Download cedar-cli.pyz, open a terminal in its folder, then run this command against the current site.",
    copy: "Copy command",
    copied: "Copied",
    manual: "Select the command and copy it manually.",
    result: 'Success returns {"status": "ok"} with exit code 0. Connection or response errors return exit code 1.',
    reference: "Command reference",
    health: "Check whether the API is reachable and returns a healthy status.",
    url: "Pass the base URL of the Web deployment or API server. The client adds /api/health.",
    help: "List the available commands.",
    options: "Show the health command’s options.",
  },
  "zh-CN": {
    title: "命令行客户端",
    intro: "在终端或脚本里检查 CEDAR 服务是否可用。",
    download: "下载 CLI",
    requirements: "Python 3.12 或 3.13 · 仅使用标准库",
    platform: "命令示例适用系统",
    guide: "快速开始",
    step: "下载 cedar-cli.pyz，在文件所在目录打开终端，运行下方命令检查当前站点。",
    copy: "复制命令",
    copied: "已复制",
    manual: "请选择命令文本并手动复制。",
    result: '成功时输出 {"status": "ok"}，退出码为 0。连接失败或响应异常时退出码为 1。',
    reference: "命令参考",
    health: "检查 API 能否连接，以及响应中的服务状态是否正常。",
    url: "填写 Web 部署地址或 API 基础地址，客户端会自动追加 /api/health。",
    help: "列出可用命令。",
    options: "查看 health 的参数说明。",
  },
};

export function CliPage({ locale }: { locale: Locale }) {
  const text = labels[locale];
  const [windows, setWindows] = useState(navigator.platform.startsWith("Win"));
  const [copyState, setCopyState] = useState<"idle" | "done" | "manual">("idle");
  const command = (windows ? "py -3" : "python3") + " cedar-cli.pyz health --api-url " + window.location.origin;

  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(command);
      setCopyState("done");
    } catch {
      setCopyState("manual");
    }
  }

  return (
    <article className="cli-page">
      <h1>{text.title}</h1>
      <p>{text.intro}</p>
      <a className="download" href="/downloads/cedar-cli.pyz" download="cedar-cli.pyz">{text.download}</a>
      <small>{text.requirements}</small>
      <section>
        <h2>{text.guide}</h2>
        <p>{text.step}</p>
        <label>
          {text.platform}
          <select
            value={windows ? "win" : "unix"}
            onChange={event => {
              setWindows(event.target.value === "win");
              setCopyState("idle");
            }}
          >
            <option value="unix">macOS / Linux</option>
            <option value="win">Windows</option>
          </select>
        </label>
        <div className="command">
          <code>{command}</code>
          <button type="button" onClick={copyCommand}>
            {copyState === "done" ? text.copied : text.copy}
          </button>
        </div>
        {copyState === "manual" && <small role="status">{text.manual}</small>}
        <p>{text.result}</p>
      </section>
      <section>
        <h2>{text.reference}</h2>
        <dl>
          <dt><code>health</code></dt><dd>{text.health}</dd>
          <dt><code>health --api-url URL</code></dt><dd>{text.url}</dd>
          <dt><code>--help</code></dt><dd>{text.help}</dd>
          <dt><code>health --help</code></dt><dd>{text.options}</dd>
        </dl>
      </section>
    </article>
  );
}
