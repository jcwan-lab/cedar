import { useLocalLinks } from "../navigator/PageState";
import { useMemo, useState, type ReactNode } from "react";
import { Button, Card, Chip, Tabs } from "@heroui/react";
import {
  Activity,
  Check,
  Copy,
  Cpu,
  Database,
  Download,
  FileCode2,
  FolderKanban,
  KeyRound,
  Sparkles,
  Terminal,
} from "lucide-react";
import type { Locale } from "../../core/enums";

interface CliPageProps {
  locale: Locale;
}

interface CliCommandEntry {
  kind: "read" | "action";
  titleZh: string;
  titleEn: string;
  descZh: string;
  descEn: string;
  cmd: string;
}

interface CliModuleSection {
  id: string;
  icon: ReactNode;
  titleZh: string;
  titleEn: string;
  summaryZh: string;
  summaryEn: string;
  commands: CliCommandEntry[];
}

export function CliPage({ locale }: CliPageProps) {
  const isZh = locale === "zh-CN";
  const [tab, selectTab] = useState("all");
  useLocalLinks(useMemo(() => [
    { label: isZh ? "全部命令" : "All commands", visit: () => selectTab("all") },
    { label: isZh ? "认证与工作区" : "Auth and workspace", visit: () => selectTab("auth") },
    { label: isZh ? "评估命令" : "Evaluation commands", visit: () => selectTab("evaluations") },
  ], [isZh]));
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null);
  const apiUrl = typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000";

  const sections: CliModuleSection[] = useMemo(
    () => [
      {
        id: "auth",
        icon: <KeyRound className="h-4 w-4" />,
        titleZh: "认证与工作区",
        titleEn: "Auth & Workspace",
        summaryZh: "检查服务连通性、登录并持久化 Bearer 会话、查看与切换当前工作区。",
        summaryEn: "Check API health, sign in with CLI Bearer token, and switch active workspaces.",
        commands: [
          {
            kind: "read",
            titleZh: "健康检查",
            titleEn: "API Health Check",
            descZh: "确认服务端与代理连通性，成功返回 {\"status\": \"ok\"}。",
            descEn: "Verify backend connectivity; returns {\"status\": \"ok\"} on success.",
            cmd: `python3 cedar-cli.pyz health --api-url ${apiUrl}`,
          },
          {
            kind: "action",
            titleZh: "账号登录",
            titleEn: "Sign In",
            descZh: "签发 CLI 专用 Bearer 会话（未传 --password 时会安全交互提示输入）。",
            descEn: "Sign in and persist a CLI Bearer token (prompts securely if --password is omitted).",
            cmd: `python3 cedar-cli.pyz login --api-url ${apiUrl} --username admin`,
          },
          {
            kind: "read",
            titleZh: "查看当前身份与工作区",
            titleEn: "Inspect Active Session",
            descZh: "查看当前登录用户、角色及已激活的工作区 ID。",
            descEn: "Display the signed-in user, roles, and active workspace.",
            cmd: "python3 cedar-cli.pyz whoami",
          },
          {
            kind: "read",
            titleZh: "列出可访问工作区",
            titleEn: "List Workspaces",
            descZh: "列出当前账号已加入的所有工作区与启用模块。",
            descEn: "List all workspaces and enabled modules accessible to this user.",
            cmd: "python3 cedar-cli.pyz workspace list",
          },
          {
            kind: "action",
            titleZh: "切换默认工作区",
            titleEn: "Switch Workspace",
            descZh: "按 slug 或 UUID 设定后续命令默认操作的工作区。",
            descEn: "Set the default workspace by slug or UUID for subsequent commands.",
            cmd: "python3 cedar-cli.pyz workspace use demo-lab",
          },
        ],
      },
      {
        id: "projects",
        icon: <FolderKanban className="h-4 w-4" />,
        titleZh: "项目与任务协作",
        titleEn: "Projects & Tasks",
        summaryZh: "读取项目列表、批次、三阶段步骤进度（标注/审核/验收），并支持从命令行领取与提交任务。",
        summaryEn: "Inspect projects, batches, per-step progress queues, and claim or submit task attempts.",
        commands: [
          {
            kind: "read",
            titleZh: "列出全部标注项目",
            titleEn: "List Projects",
            descZh: "返回当前工作区内可见的所有标注项目与元数据。",
            descEn: "Return all annotation projects in the active workspace.",
            cmd: "python3 cedar-cli.pyz project list",
          },
          {
            kind: "read",
            titleZh: "查看项目下的批次列表",
            titleEn: "List Project Batches",
            descZh: "查询指定项目内的所有标注批次及其绑定的模板版本。",
            descEn: "List batches and pinned template versions under a project.",
            cmd: "python3 cedar-cli.pyz project batches --project <PROJECT_ID>",
          },
          {
            kind: "read",
            titleZh: "查看我的任务队列与各步骤进度",
            titleEn: "Inspect Task Queues & Step Progress",
            descZh: "读取与 My Tasks 同源的聚合数据，包含每个步骤的待领取/进行中/已完成计数。",
            descEn: "Read My Tasks queues including per-step ready, in-progress, and completed counts.",
            cmd: "python3 cedar-cli.pyz project queues",
          },
          {
            kind: "action",
            titleZh: "领取下一条待办任务",
            titleEn: "Claim Next Task Attempt",
            descZh: "按批次与步骤原子领取任务，返回租约代次（lease_generation）与预标注基线。",
            descEn: "Atomically claim the next attempt in a batch step with lease generation and baseline payload.",
            cmd: "python3 cedar-cli.pyz task claim --batch <BATCH_ID> --step <STEP_ID>",
          },
          {
            kind: "action",
            titleZh: "提交标注结果",
            titleEn: "Submit Annotation Payload",
            descZh: "携带当前租约代次与 JSON 标注结果文件提交，自动流转到审核/验收步骤。",
            descEn: "Submit a JSON annotation payload using the active lease generation to advance workflow.",
            cmd: "python3 cedar-cli.pyz task submit --attempt <ATTEMPT_ID> --generation 1 --payload ./annotation.json",
          },
          {
            kind: "action",
            titleZh: "异步导出项目数据 / 回归至数据集",
            titleEn: "Export Project Data or Regress to Dataset",
            descZh: "按状态与格式发起项目级异步导出（download 生成 ZIP，migrate 直接回归至目标数据集）。",
            descEn: "Launch an async project export (download ZIP or migrate accepted items into a dataset).",
            cmd: "python3 cedar-cli.pyz project export --project <PROJECT_ID> --mode download --format jsonl --status accepted",
          },
          {
            kind: "read",
            titleZh: "查询后台异步任务列表与状态",
            titleEn: "List & Inspect Background Jobs",
            descZh: "查看工作区异步导出与后台作业队列（job list），或按任务 ID 追踪详细时间线（job status）。",
            descEn: "Inspect workspace async jobs (job list) or track a specific job timeline (job status).",
            cmd: "python3 cedar-cli.pyz job list && python3 cedar-cli.pyz job status --job <JOB_ID>",
          },
        ],
      },
      {
        id: "templates",
        icon: <FileCode2 className="h-4 w-4" />,
        titleZh: "模板与对话图",
        titleEn: "Templates & Dialogue",
        summaryZh: "查看并发布低代码标注模板、在提交前做契约校验，以及对多轮对话图进行校验、对比与导出。",
        summaryEn: "List, validate, and publish templates, plus validate, diff, and export dialogue graphs.",
        commands: [
          {
            kind: "read",
            titleZh: "列出标注模板与版本",
            titleEn: "List Templates",
            descZh: "查看工作区自定义模板与内置 Dialogue 模板的所有版本及状态。",
            descEn: "List custom and built-in templates along with draft/published versions.",
            cmd: "python3 cedar-cli.pyz template list",
          },
          {
            kind: "read",
            titleZh: "按模板契约校验本地样本",
            titleEn: "Validate Sample JSON",
            descZh: "将本地样本 JSON 与指定模板版本比对，精确返回缺失或类型不符的字段路径。",
            descEn: "Validate a local sample JSON against a template version with deterministic field paths.",
            cmd: "python3 cedar-cli.pyz template validate --template <TEMPLATE_ID> --version <VERSION_ID> --sample ./sample.json",
          },
          {
            kind: "action",
            titleZh: "发布冻结模板版本",
            titleEn: "Publish Template Version",
            descZh: "将草稿模板冻结为不可变版本，供新批次绑定使用。",
            descEn: "Freeze a draft template version so batches can bind to it.",
            cmd: "python3 cedar-cli.pyz template publish --template <TEMPLATE_ID> --version <VERSION_ID>",
          },
          {
            kind: "read",
            titleZh: "校验对话图 JSON",
            titleEn: "Validate Dialogue Graph",
            descZh: "校验多轮分支对话图的端口连线合法性，返回规范化摘要与问题列表。",
            descEn: "Validate dialogue graph nodes, ports, and edges; returns canonical digest and issues.",
            cmd: "python3 cedar-cli.pyz dialogue validate ./dialogue.json",
          },
          {
            kind: "read",
            titleZh: "对比两份对话图差异",
            titleEn: "Diff Two Dialogue Graphs",
            descZh: "对比左右两份对话图 JSON，返回规范摘要与逐项差异说明。",
            descEn: "Compare two dialogue graph JSON files and print canonical digests and differences.",
            cmd: "python3 cedar-cli.pyz dialogue diff ./left.json ./right.json",
          },
          {
            kind: "action",
            titleZh: "导出无损对话包 (cedar-exchange-v1)",
            titleEn: "Export Dialogue Revisions Package",
            descZh: "按逗号分隔的修订 ID 导出 manifest.json、samples.jsonl 与 conversations.jsonl 到指定目录。",
            descEn: "Export comma-separated revision UUIDs into manifest.json, samples.jsonl, and conversations.jsonl.",
            cmd: "python3 cedar-cli.pyz dialogue export --revisions <REV_ID_1>,<REV_ID_2> --out-dir ./dialogue-out",
          },
        ],
      },
      {
        id: "datasets",
        icon: <Database className="h-4 w-4" />,
        titleZh: "数据集、血缘与导出",
        titleEn: "Datasets, Lineage & Exports",
        summaryZh: "读取数据集与冻结版本清单、查询跨模块血缘，发起版本发布与异步训练集反映射导出任务。",
        summaryEn: "Inspect datasets, frozen versions, and cross-module lineage; publish versions and launch async exports.",
        commands: [
          {
            kind: "read",
            titleZh: "列出有权限的数据集",
            titleEn: "List Datasets",
            descZh: "按当前用户的目录权限返回可见数据集及成员数量。",
            descEn: "List datasets visible under the user's folder ACLs.",
            cmd: "python3 cedar-cli.pyz dataset list",
          },
          {
            kind: "read",
            titleZh: "列出冻结版本（train / test）",
            titleEn: "List Frozen Versions",
            descZh: "按用途筛选不可变数据集版本，快速拿到版本 ID 与 manifest_digest。",
            descEn: "Filter published train/test dataset versions with IDs and manifest SHA-256 digests.",
            cmd: "python3 cedar-cli.pyz dataset versions --purpose test",
          },
          {
            kind: "read",
            titleZh: "查询跨模块数据血缘",
            titleEn: "Trace Version Lineage",
            descZh: "返回版本派生链（v1→v2）、上游 Project/Batch/修订链以及下游导出与 Argo 评测记录。",
            descEn: "Inspect version derivation chain, upstream Project/Batch revisions, and downstream exports/evaluations.",
            cmd: "python3 cedar-cli.pyz dataset lineage --version <DATASET_VERSION_ID>",
          },
          {
            kind: "action",
            titleZh: "发布冻结数据集版本",
            titleEn: "Publish Frozen Version",
            descZh: "将已回归的样本冻结为 train 或 test 版本，并校验同一 split-batch 无交集。",
            descEn: "Freeze regressed members into an immutable train/test version with split-overlap checks.",
            cmd: "python3 cedar-cli.pyz dataset publish --dataset <DATASET_ID> --purpose train --split-batch split-01",
          },
          {
            kind: "action",
            titleZh: "发起异步训练导出任务",
            titleEn: "Launch Async Training Export",
            descZh: "按 CSV/JSONL 格式及可选反映射规则发起后台导出（默认轮询至完成并返回签名下载 URL，可加 --no-wait 立即返回）。",
            descEn: "Trigger an async CSV/JSONL export with optional reverse mapping (polls until ready unless --no-wait).",
            cmd: "python3 cedar-cli.pyz dataset export --version <DATASET_VERSION_ID> --format csv --recipe whisper-train-v1",
          },
        ],
      },
      {
        id: "evaluations",
        icon: <Activity className="h-4 w-4" />,
        titleZh: "Runner、模型与 Argo 评估",
        titleEn: "Runners, Models & Evaluations",
        summaryZh: "查询已发布的 Argo Runner 与模型版本，一键发起/触发/重跑评估任务，并拉取结构化指标与逐条预测报告。",
        summaryEn: "Discover published Argo runners and models, launch/trigger/rerun evaluations, and fetch structured reports.",
        commands: [
          {
            kind: "read",
            titleZh: "列出 Argo Runners 及已发布版本",
            titleEn: "List Argo Runners",
            descZh: "查看所有 Runner 及其 WorkflowTemplate 版本 ID，用于拼装评估命令。",
            descEn: "List Argo Runners and published WorkflowTemplate version IDs.",
            cmd: "python3 cedar-cli.pyz runner list",
          },
          {
            kind: "read",
            titleZh: "列出已注册模型版本",
            titleEn: "List Models",
            descZh: "查看待评测模型与固定版本 ID（托管服务版本号或 @sha256 容器镜像）。",
            descEn: "List registered candidate models and pinned version IDs.",
            cmd: "python3 cedar-cli.pyz model list",
          },
          {
            kind: "action",
            titleZh: "发起 Argo 模型评估任务",
            titleEn: "Launch Argo Evaluation Run",
            descZh: "绑定冻结测试集版本 + 模型版本 + Runner 版本与业务参数，提交新的 Argo 评估任务。",
            descEn: "Bind a frozen test dataset version, model version, and runner version to submit a new evaluation run.",
            cmd: `python3 cedar-cli.pyz eval run --dataset-version <TEST_VERSION_ID> --model-version <MODEL_VERSION_ID> --runner-version <RUNNER_VERSION_ID> --inputs '{"language":"en"}'`,
          },
          {
            kind: "action",
            titleZh: "立即触发或重跑评估任务",
            titleEn: "Trigger or Rerun Evaluation",
            descZh: "立即触发排队中的任务（trigger），或对已有评估发起新一次 Attempt 重跑（rerun）。",
            descEn: "Immediately trigger a queued run or start a fresh attempt via rerun.",
            cmd: "python3 cedar-cli.pyz eval trigger --run <RUN_ID>",
          },
          {
            kind: "read",
            titleZh: "查询评估列表 / 状态 / 完整报告",
            titleEn: "List Runs, Check Status & Fetch Report",
            descZh: "读取任务状态（eval status）或完整指标与逐条样本预测明细（eval report）。",
            descEn: "List all runs, inspect live attempt status, or pull summary metrics and per-sample predictions.",
            cmd: "python3 cedar-cli.pyz eval report --run <RUN_ID>",
          },
          {
            kind: "action",
            titleZh: "导出本地化评估报告 (JSON / Markdown)",
            titleEn: "Export Localized Evaluation Report",
            descZh: "导出指定语言与格式的完整评估报告（支持 --format json 或 markdown，可选 --attempt）。",
            descEn: "Export a localized evaluation report in JSON or Markdown format (optional --attempt).",
            cmd: "python3 cedar-cli.pyz eval report-export --run <RUN_ID> --format markdown --locale en --out ./report.md",
          },
        ],
      },
    ],
    [apiUrl],
  );

  async function handleCopy(cmd: string) {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopiedCmd(cmd);
      setTimeout(() => setCopiedCmd(prev => (prev === cmd ? null : prev)), 1800);
    } catch {
      // Clipboard API unavailable in restricted context
    }
  }

  function renderSection(section: CliModuleSection) {
    return (
      <Card key={section.id} className="rounded-2xl border border-cedar-border bg-white p-1 shadow-xs">
        <Card.Header className="flex flex-wrap items-center justify-between gap-2 border-b border-cedar-separator px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-cedar-primary-soft text-cedar-primary">
              {section.icon}
            </div>
            <div>
              <Card.Title className="text-sm font-bold text-cedar-ink">
                {isZh ? section.titleZh : section.titleEn}
              </Card.Title>
              <p className="text-xs text-cedar-muted">{isZh ? section.summaryZh : section.summaryEn}</p>
            </div>
          </div>
          <Chip size="sm" variant="soft">
            {section.commands.length} {isZh ? "条命令" : "commands"}
          </Chip>
        </Card.Header>

        <Card.Content className="space-y-3 p-4">
          {section.commands.map(entry => {
            const isCopied = copiedCmd === entry.cmd;
            return (
              <div
                key={entry.cmd}
                className="rounded-xl border border-cedar-separator bg-cedar-bg/70 px-4 py-3 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Chip
                      size="sm"
                      variant="soft"
                      color={entry.kind === "action" ? "success" : "accent"}
                    >
                      {entry.kind === "action"
                        ? isZh
                          ? "发起 / 执行"
                          : "ACTION"
                        : isZh
                          ? "读取 / 查询"
                          : "READ"}
                    </Chip>
                    <span className="text-xs font-semibold text-cedar-ink">
                      {isZh ? entry.titleZh : entry.titleEn}
                    </span>
                  </div>
                  <Button size="sm" variant="ghost" onPress={() => void handleCopy(entry.cmd)}>
                    {isCopied ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                        <span className="text-emerald-700">{isZh ? "已复制" : "Copied"}</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" />
                        {isZh ? "复制" : "Copy"}
                      </>
                    )}
                  </Button>
                </div>
                <p className="text-xs text-cedar-muted">{isZh ? entry.descZh : entry.descEn}</p>
                <div className="overflow-x-auto rounded-lg border border-[#e7e4f3] bg-white px-3 py-2">
                  <code className="whitespace-nowrap font-mono text-xs text-cedar-ink">{entry.cmd}</code>
                </div>
              </div>
            );
          })}
        </Card.Content>
      </Card>
    );
  }

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Header & Download Banner */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold tracking-tight text-cedar-ink">
            <Terminal className="h-5 w-5 text-cedar-primary" />
            {isZh ? "CEDAR 命令行客户端 (CLI)" : "CEDAR Command-Line Client (CLI)"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "零第三方依赖的单文件 Python zipapp，覆盖全部核心模块的只读查询、血缘追踪与任务发起；stdout 恒定输出结构化 JSON，天然适配本地 Agent 自动化编排。"
              : "Zero-dependency single-file Python zipapp covering read queries, lineage tracing, and task launching across every module. Structured JSON on stdout makes it ideal for local Agents and scripts."}
          </p>
        </div>
        <a href="/downloads/cedar-cli.pyz" download="cedar-cli.pyz">
          <Button variant="primary" size="sm">
            <Download className="h-4 w-4" />
            {isZh ? "下载 cedar-cli.pyz" : "Download cedar-cli.pyz"}
          </Button>
        </a>
      </div>

      {/* Agent & Output Contract Callout */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e0e4ff] bg-[#f5f6ff] px-5 py-3.5 text-xs text-[#3730a3]">
        <div className="flex items-center gap-2.5">
          <Sparkles className="h-4 w-4 shrink-0 text-[#6366f1]" />
          <span>
            {isZh
              ? "Agent 友好约定：所有命令成功时仅向 stdout 输出 JSON（可直接管道给 jq 或本地 Coding Agent），错误诊断写入 stderr 并返回非 0 退出码。"
              : "Agent-friendly contract: every command prints pure JSON to stdout (pipe straight into jq or a local Agent), diagnostics to stderr, and standard exit codes."}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <Chip size="sm" variant="soft" color="accent">
            Python 3.12+
          </Chip>
          <Chip size="sm" variant="soft">
            <Cpu className="mr-1 inline h-3 w-3" />
            Zero Deps
          </Chip>
        </div>
      </div>

      {/* Module Tabs */}
      <Tabs selectedKey={tab} onSelectionChange={key => selectTab(String(key))} className="w-full">
        <Tabs.ListContainer>
          <Tabs.List aria-label="CLI Modules" className="flex flex-wrap gap-1 bg-cedar-surface-muted p-1 rounded-xl">
            <Tabs.Tab id="all" className="px-3 py-1.5 text-xs font-medium">
              {isZh ? "全部模块" : "All Modules"}
              <Tabs.Indicator />
            </Tabs.Tab>
            {sections.map(s => (
              <Tabs.Tab key={s.id} id={s.id} className="px-3 py-1.5 text-xs font-medium">
                {isZh ? s.titleZh : s.titleEn}
                <Tabs.Indicator />
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs.ListContainer>

        <Tabs.Panel id="all" className="space-y-5 pt-4">
          {sections.map(renderSection)}
        </Tabs.Panel>

        {sections.map(s => (
          <Tabs.Panel key={s.id} id={s.id} className="pt-4">
            {renderSection(s)}
          </Tabs.Panel>
        ))}
      </Tabs>
    </div>
  );
}
