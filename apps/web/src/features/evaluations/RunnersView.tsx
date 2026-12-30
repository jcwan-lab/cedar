import { useRegistryChange } from "../navigator/PageState";
import { useEffect, useState } from "react";
import { Tabs } from "@heroui/react";
import { Box, Cpu } from "lucide-react";
import { listModels, listRunners } from "../../core/api/evaluation";
import { fetchWorkspaceTemplates } from "../../core/api/templates";
import type { Locale } from "../../core/enums";
import type { ModelSummary, RunnerSummary } from "../../core/types/evaluation";
import type { TemplateItem } from "../../core/types/templates";
import { ModelsRegistryTab } from "./ModelsRegistryTab";
import { RunnersRegistryTab } from "./RunnersRegistryTab";

interface RunnersViewProps {
  workspaceId: string;
  locale: Locale;
}

export function RunnersView({ workspaceId, locale }: RunnersViewProps) {
  const isZh = locale === "zh-CN";
  const [runners, setRunners] = useState<RunnerSummary[]>([]);
  const [models, setModels] = useState<ModelSummary[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useRegistryChange(refresh);

  async function refresh() {
    setError(null);
    const [rRes, mRes, tRes] = await Promise.all([
      listRunners(workspaceId),
      listModels(workspaceId),
      fetchWorkspaceTemplates(workspaceId),
    ]);
    if (rRes.ok) setRunners(rRes.data);
    else setError(rRes.error?.message ?? "Failed to load runners");
    if (mRes.ok) setModels(mRes.data);
    if (tRes.ok) setTemplates(tRes.data);
  }

  useEffect(() => {
    void refresh();
  }, [workspaceId]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
          {isZh ? "评估 Runner 与模型版本" : "Argo Runners & Models"}
        </h1>
        <p className="mt-1 text-sm text-cedar-muted">
          {isZh
            ? "可视化创建、编辑与发布 Argo WorkflowTemplate 三阶段流水线，并管理可复现的模型版本。"
            : "Visually create, edit, and publish 3-stage Argo WorkflowTemplates and pinned model versions."}
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      <Tabs defaultSelectedKey={new URLSearchParams(window.location.search).get("tab")==="models" ? "models":"runners"} className="w-full">
        <Tabs.ListContainer>
          <Tabs.List aria-label="Runner and Model Tabs" className="bg-cedar-surface-muted p-1 rounded-xl">
            <Tabs.Tab id="runners" className="px-4 py-1.5 text-sm font-medium">
              <Cpu className="mr-1.5 inline h-4 w-4" />
              {isZh ? `Argo Runners (${runners.length})` : `Argo Runners (${runners.length})`}
              <Tabs.Indicator />
            </Tabs.Tab>
            <Tabs.Tab id="models" className="px-4 py-1.5 text-sm font-medium">
              <Box className="mr-1.5 inline h-4 w-4" />
              {isZh ? `模型版本库 (${models.length})` : `Model Registry (${models.length})`}
              <Tabs.Indicator />
            </Tabs.Tab>
          </Tabs.List>
        </Tabs.ListContainer>

        <Tabs.Panel id="runners" className="pt-4">
          <RunnersRegistryTab
            workspaceId={workspaceId}
            locale={locale}
            runners={runners}
            models={models}
            templates={templates}
            onChanged={refresh}
          />
        </Tabs.Panel>

        <Tabs.Panel id="models" className="pt-4">
          <ModelsRegistryTab
            workspaceId={workspaceId}
            locale={locale}
            models={models}
            onChanged={refresh}
          />
        </Tabs.Panel>
      </Tabs>
    </div>
  );
}
