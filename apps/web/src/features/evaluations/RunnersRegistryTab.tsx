import { RecordId } from "../../components/RecordId";
import { usePageLayer } from "../navigator/PageState";
import { useEffect, useState } from "react";
import { Button, Chip, Input } from "@heroui/react";
import { CheckCircle2, Copy, Eye, GitBranch, Pencil, Plus, Rocket } from "lucide-react";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import {
  createRunnerApi,
  publishRunnerVersionApi,
  updateRunnerApi,
} from "../../core/api/evaluation";
import type { Locale } from "../../core/enums";
import type { ModelSummary, RunnerSummary, RunnerVersionSummary } from "../../core/types/evaluation";
import type { TemplateItem } from "../../core/types/templates";
import { RunnerDagDesigner } from "./RunnerDagDesigner";

interface RunnersRegistryTabProps {
  workspaceId: string;
  locale: Locale;
  runners: RunnerSummary[];
  models?: ModelSummary[];
  templates: TemplateItem[];
  onChanged: () => Promise<void>;
}

interface DagEditorSession {
  runner: RunnerSummary;
  sourceVersion: RunnerVersionSummary | null;
  mode: "create" | "edit_draft" | "view_published";
}

export function RunnersRegistryTab({
  workspaceId,
  locale,
  runners,
  models = [],
  templates,
  onChanged,
}: RunnersRegistryTabProps) {
  const isZh = locale === "zh-CN";
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Full-page DAG Designer navigation state
  const [dagSession, setDagSession] = useState<DagEditorSession | null>(null);
  usePageLayer(dagSession ? {view:"dag", object_id:dagSession.runner.id, runner_version_id:dagSession.sourceVersion?.id} : null, dagSession?.runner.name, 3);
  const [deepLinkHandled, setDeepLinkHandled] = useState(false);

  useEffect(() => {
    if (deepLinkHandled || runners.length === 0) return;
    const params = new URLSearchParams(window.location.search);
    const urlRunnerVersionId = params.get("runnerVersionId");
    const urlRunnerId = params.get("runnerId");
    if (urlRunnerVersionId) {
      for (const r of runners) {
        const ver = r.versions.find(v => v.id === urlRunnerVersionId);
        if (ver) {
          setDagSession({
            runner: r,
            sourceVersion: ver,
            mode: ver.status === "draft" ? "edit_draft" : "view_published",
          });
          break;
        }
      }
      setDeepLinkHandled(true);
    } else if (urlRunnerId) {
      const r = runners.find(item => item.id === urlRunnerId);
      if (r && r.versions[0]) {
        const ver = r.versions[0];
        setDagSession({
          runner: r,
          sourceVersion: ver,
          mode: ver.status === "draft" ? "edit_draft" : "view_published",
        });
      }
      setDeepLinkHandled(true);
    }
  }, [runners, deepLinkHandled]);

  // Create / Edit Runner metadata modal
  const [runnerModalOpen, setRunnerModalOpen] = useState(false);
  const [editingRunner, setEditingRunner] = useState<RunnerSummary | null>(null);
  const [runnerName, setRunnerName] = useState("");
  const [runnerDesc, setRunnerDesc] = useState("");

  const templateNameById = new Map(templates.map(t => [t.id, t.name]));

  // Jump to full-page Visual Argo DAG Designer
  if (dagSession) {
    const freshRunner = runners.find(r => r.id === dagSession.runner.id) ?? dagSession.runner;
    return (
      <RunnerDagDesigner
        key={`${freshRunner.id}-${dagSession.sourceVersion?.id ?? "new"}-${dagSession.mode}`}
        workspaceId={workspaceId}
        locale={locale}
        runner={freshRunner}
        sourceVersion={dagSession.sourceVersion}
        mode={dagSession.mode}
        models={models}
        templates={templates}
        onBack={() => setDagSession(null)}
        onSaved={onChanged}
        onSwitchToClone={
          dagSession.mode === "view_published"
            ? () =>
                setDagSession({
                  runner: freshRunner,
                  sourceVersion: dagSession.sourceVersion,
                  mode: "create",
                })
            : undefined
        }
      />
    );
  }

  function openCreateRunnerModal() {
    setError(null);
    setEditingRunner(null);
    setRunnerName("");
    setRunnerDesc("");
    setRunnerModalOpen(true);
  }

  function openEditRunnerModal(runner: RunnerSummary) {
    setError(null);
    setEditingRunner(runner);
    setRunnerName(runner.name);
    setRunnerDesc(runner.description);
    setRunnerModalOpen(true);
  }

  async function handleSaveRunner() {
    if (!runnerName.trim()) return;
    setError(null);
    setNotice(null);
    const res = editingRunner
      ? await updateRunnerApi(workspaceId, editingRunner.id, {
          name: runnerName.trim(),
          description: runnerDesc.trim(),
        })
      : await createRunnerApi(workspaceId, {
          name: runnerName.trim(),
          description: runnerDesc.trim(),
        });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to save runner");
      return;
    }
    setRunnerModalOpen(false);
    await onChanged();
    if (!editingRunner) {
      // Newly created runner -> jump straight into DAG Designer to build v1!
      setDagSession({ runner: res.data, sourceVersion: null, mode: "create" });
      return;
    }
    setNotice(isZh ? `已更新 Runner「${res.data.name}」` : `Updated runner "${res.data.name}"`);
  }

  async function handlePublishVersion(runnerId: string, versionId: string, label: string) {
    setError(null);
    setNotice(null);
    const res = await publishRunnerVersionApi(workspaceId, runnerId, versionId);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to publish runner version");
      return;
    }
    setNotice(isZh ? `已发布不可变 Runner 版本 ${label}` : `Published immutable runner version ${label}`);
    await onChanged();
  }

  const columns: TableColumnDef<RunnerSummary>[] = [
    {
      key: "name",
      header: isZh ? "Runner 名称" : "Runner",
      render: r => (
        <div>
          <div className="font-semibold text-[#1e1b2e]">{r.name}</div>
          <div className="text-xs text-[#64607a]">{r.description}</div>
        </div>
      ),
    },
    {
      key: "versions",
      header: isZh ? "版本 & Argo DAG 流水线" : "Versions & Argo DAG",
      render: r =>
        r.versions.length === 0 ? (
          <span className="text-xs text-[#8e8aa6]">{isZh ? "尚未编排 DAG 版本" : "No DAG versions yet"}</span>
        ) : (
          <div className="space-y-1.5">
            {r.versions.map(v => (
              <div
                key={v.id}
                className="flex flex-wrap items-center gap-2 rounded-lg border border-[#eceaf4] bg-[#faf9fc] px-2.5 py-1.5 text-xs"
              >
                <Chip size="sm" variant="soft" color={v.status === "published" ? "success" : "warning"}>
                  v{v.version} · {v.status}
                </Chip>
                <span className="font-mono text-[#1e1b2e]">{v.workflow_template_name}</span>
                <RecordId value={v.id} displayId={v.display_id} locale={locale} />
                <Chip size="sm" variant="soft">
                  {templateNameById.get(v.template_id) ?? v.template_id.slice(0, 8)}
                </Chip>
                <span className="text-[11px] text-[#64607a]">ns:{v.namespace}</span>
                {v.status === "draft" ? (
                  <div className="ml-auto flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="secondary"
                      onPress={() => setDagSession({ runner: r, sourceVersion: v, mode: "edit_draft" })}
                    >
                      <GitBranch className="h-3 w-3" />
                      {isZh ? "编排 DAG" : "Edit DAG"}
                    </Button>
                    <Button
                      size="sm"
                      variant="primary"
                      onPress={() => void handlePublishVersion(r.id, v.id, `${r.name} v${v.version}`)}
                    >
                      <Rocket className="h-3 w-3" />
                      {isZh ? "发布" : "Publish"}
                    </Button>
                  </div>
                ) : (
                  <div className="ml-auto flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="ghost"
                      onPress={() => setDagSession({ runner: r, sourceVersion: v, mode: "view_published" })}
                    >
                      <Eye className="h-3 w-3" />
                      {isZh ? "查看 DAG" : "View DAG"}
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onPress={() => setDagSession({ runner: r, sourceVersion: v, mode: "create" })}
                    >
                      <Copy className="h-3 w-3" />
                      {isZh ? "派生新版本" : "Clone"}
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
        ),
    },
    {
      key: "actions",
      header: isZh ? "操作" : "Actions",
      align: "right",
      render: r => (
        <div className="flex items-center justify-end gap-1.5">
          <Button size="sm" variant="ghost" onPress={() => openEditRunnerModal(r)}>
            <Pencil className="h-3.5 w-3.5" />
            {isZh ? "编辑" : "Edit"}
          </Button>
          <Button
            size="sm"
            variant="primary"
            onPress={() => setDagSession({ runner: r, sourceVersion: null, mode: "create" })}
          >
            <GitBranch className="h-3.5 w-3.5" />
            {isZh ? "编排新版本 DAG" : "New DAG Version"}
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-[#64607a]">
          {isZh
            ? "点击任意版本的「查看 DAG / 编排 DAG」或「编排新版本 DAG」，即可跳转全屏交互式 Argo DAG 画布（支持任意多分支分流与汇合）。"
            : 'Click "View DAG", "Edit DAG", or "New DAG Version" to open the full-page Argo DAG canvas with branching and merging.'}
        </p>
        <Button variant="primary" size="sm" onPress={openCreateRunnerModal}>
          <Plus className="h-4 w-4" />
          {isZh ? "新建 Runner" : "New Runner"}
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}

      <PaginatedTable
        navigatorView="runners"
        rows={runners}
        rowKey={r => r.id}
        columns={columns}
        locale={locale}
        searchPlaceholder={isZh ? "搜索 Runner 名称..." : "Search runners..."}
        searchFilter={(r, q) =>
          r.name.toLowerCase().includes(q) || r.description.toLowerCase().includes(q)
        }
        emptyTitle={isZh ? "尚未注册 Argo Runner" : "No Argo Runners yet"}
        emptyDescription={
          isZh
            ? "点击右上角「新建 Runner」后将自动进入全屏 Argo DAG 编排画布。"
            : 'Click "New Runner" to open the full-page Argo DAG canvas.'
        }
      />

      {/* Create / Edit Runner Modal */}
      <ModalDialog
        open={runnerModalOpen}
        onClose={() => setRunnerModalOpen(false)}
        title={
          editingRunner
            ? isZh
              ? `编辑 Runner · ${editingRunner.name}`
              : `Edit Runner · ${editingRunner.name}`
            : isZh
              ? "新建 Argo 评测 Runner"
              : "New Argo Evaluation Runner"
        }
        subtitle={
          isZh
            ? "创建后将直接跳转至 Argo DAG 可视化画布编排 v1 流水线。"
            : "After creating, you will jump straight into the Argo DAG canvas to design v1."
        }
        footer={
          <>
            <Button variant="secondary" size="sm" onPress={() => setRunnerModalOpen(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={!runnerName.trim()} onPress={() => void handleSaveRunner()}>
              {editingRunner
                ? isZh
                  ? "保存修改"
                  : "Save Changes"
                : isZh
                  ? "创建并进入 DAG 画布"
                  : "Create & Open DAG"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-[#64607a]">{isZh ? "Runner 名称" : "Runner Name"}</label>
            <Input
              placeholder={isZh ? "例如：Whisper ASR WER Evaluator" : "e.g. Whisper ASR WER Evaluator"}
              value={runnerName}
              onChange={e => setRunnerName(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-[#64607a]">{isZh ? "功能说明" : "Description"}</label>
            <Input
              placeholder={isZh ? "简述该 Runner 计算的指标与适用场景" : "Describe metrics and benchmark scope"}
              value={runnerDesc}
              onChange={e => setRunnerDesc(e.target.value)}
            />
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
