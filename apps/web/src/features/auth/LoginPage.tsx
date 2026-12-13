import { useState, type FormEvent } from "react";
import { Button, Card, Chip, Input } from "@heroui/react";
import { Globe, Lock, Terminal, User } from "lucide-react";
import type { ConnectionState, Locale } from "../../core/enums";
import type { AppMessages } from "../../core/i18n/messages";

interface LoginPageProps {
  text: AppMessages;
  locale: Locale;
  apiStatus: ConnectionState;
  error: string | null;
  submitting: boolean;
  onLocaleChange: (locale: Locale) => void;
  onSubmit: (username: string, password: string) => void;
  onOpenCli?: () => void;
}

export function LoginPage({
  text,
  locale,
  apiStatus,
  error,
  submitting,
  onLocaleChange,
  onSubmit,
  onOpenCli,
}: LoginPageProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const isZh = locale === "zh-CN";

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!username.trim() || !password) return;
    onSubmit(username.trim(), password);
  }

  return (
    <div className="flex min-h-screen w-full flex-col items-center justify-center bg-[radial-gradient(ellipse_at_top,_rgba(99,102,241,0.10),_transparent_55%),radial-gradient(ellipse_at_bottom_right,_rgba(255,107,107,0.08),_transparent_50%),#faf9fc] px-4">
      <div className="fixed right-6 top-5 flex items-center gap-3">
        <Chip size="sm" variant="soft" color={apiStatus === "online" ? "success" : "danger"}>
          <span
            className={`mr-1.5 inline-block h-1.5 w-1.5 rounded-full ${
              apiStatus === "online" ? "bg-emerald-500" : "bg-red-500"
            }`}
          />
          {text[apiStatus]}
        </Chip>
        <div className="flex items-center rounded-xl border border-cedar-border bg-white p-0.5">
          <button
            type="button"
            onClick={() => onLocaleChange("en")}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
              locale === "en" ? "bg-cedar-primary-soft text-cedar-primary-hover" : "text-cedar-muted"
            }`}
          >
            EN
          </button>
          <button
            type="button"
            onClick={() => onLocaleChange("zh-CN")}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
              locale === "zh-CN" ? "bg-cedar-primary-soft text-cedar-primary-hover" : "text-cedar-muted"
            }`}
          >
            中文
          </button>
        </div>
      </div>

      <Card className="w-full max-w-[420px] rounded-3xl border border-cedar-border bg-white/95 shadow-[0_20px_50px_rgba(30,27,46,0.08)] p-2">
        <Card.Header className="flex flex-col items-center gap-3 pb-2 pt-6 text-center">
          <div className="flex items-center gap-2.5">
            <img src="/favicon.svg" alt="CEDAR" className="h-10 w-10" />
            <span className="text-2xl font-bold tracking-[0.14em] text-cedar-ink">CEDAR</span>
          </div>
          <p className="max-w-xs text-xs leading-relaxed text-cedar-muted">{text.description}</p>
        </Card.Header>

        <Card.Content className="px-6 pb-6 pt-3">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-cedar-muted">{text.username}</label>
              <div className="relative">
                <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-cedar-subtle" />
                <Input
                  value={username}
                  onChange={e => setUsername(e.target.value)}
                  autoComplete="username"
                  placeholder={isZh ? "输入用户名" : "Enter username"}
                  className="w-full pl-9"
                  required
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-cedar-muted">{text.password}</label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-cedar-subtle" />
                <Input
                  type="password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  autoComplete="current-password"
                  placeholder={isZh ? "输入密码" : "Enter password"}
                  className="w-full pl-9"
                  required
                />
              </div>
            </div>

            {error && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
                {error}
              </div>
            )}

            <Button type="submit" variant="primary" fullWidth isDisabled={submitting} className="h-10 font-semibold">
              {submitting ? text.signingIn : text.signIn}
            </Button>
          </form>

          <div className="mt-5 flex flex-col items-center gap-2 text-[11px] text-cedar-subtle">
            <div className="flex items-center justify-center gap-1.5">
              <Globe className="h-3.5 w-3.5" />
              <span>{isZh ? "数据整理 · 版本管理 · 原生 Argo 模型评估" : "Curation · Versioning · Native Argo Evaluation"}</span>
            </div>
            {onOpenCli && (
              <button
                type="button"
                onClick={onOpenCli}
                className="inline-flex items-center gap-1.5 font-medium text-cedar-primary hover:underline"
              >
                <Terminal className="h-3.5 w-3.5" />
                {isZh ? "免登录访问 CLI 客户端与文档 (/cli)" : "Open CLI Client & Docs without signing in (/cli)"}
              </button>
            )}
          </div>
        </Card.Content>
      </Card>
    </div>
  );
}
