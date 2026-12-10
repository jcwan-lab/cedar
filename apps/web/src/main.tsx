import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { CliPage } from "./cli-page";
import "./style.css";

const messages = {
  en: {
    description: "Data curation, dataset versioning and model evaluation",
    language: "Language",
    checking: "Connecting to API…",
    online: "API connected",
    offline: "API unavailable",
  },
  "zh-CN": {
    description: "数据整理、数据集版本管理与模型评估",
    language: "语言",
    checking: "正在连接 API…",
    online: "API 已连接",
    offline: "API 无法连接",
  },
} as const;

type Locale = keyof typeof messages;
type Connection = "checking" | "online" | "offline";

function App() {
  const [locale, setLocale] = useState<Locale>(() =>
    localStorage.getItem("cedar.locale") === "zh-CN" ? "zh-CN" : "en",
  );
  const [connection, setConnection] = useState<Connection>("checking");
  const text = messages[locale];
  const isCliPage = ["/cli", "/cli/"].includes(window.location.pathname);

  useEffect(() => {
    document.documentElement.lang = locale;
    localStorage.setItem("cedar.locale", locale);
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    async function checkConnection() {
      try {
        const response = await fetch("/api/health", { signal: controller.signal });
        const body = response.ok ? await response.json() : null;
        setConnection(body?.status === "ok" ? "online" : "offline");
      } catch {
        if (!controller.signal.aborted) setConnection("offline");
      }
    }
    void checkConnection();
    return () => controller.abort();
  }, []);

  return (
    <main>
      <header>
        <nav><a href="/">CEDAR</a><a href="/cli" aria-current={isCliPage ? "page" : undefined}>CLI</a></nav>
        <span role="status" className={connection}>{text[connection]}</span>
        <label>
          {text.language}
          <select value={locale} onChange={event => setLocale(event.target.value === "zh-CN" ? "zh-CN" : "en")}>
            <option value="en">English</option>
            <option value="zh-CN">简体中文</option>
          </select>
        </label>
      </header>
      {isCliPage ? <CliPage locale={locale} /> : <>
        <h1>CEDAR</h1>
        <p>{text.description}</p>
      </>}
    </main>
  );
}

const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);
