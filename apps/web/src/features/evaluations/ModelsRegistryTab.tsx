import { RecordId } from "../../components/RecordId";
import { useState } from "react";
import { Button, Chip, Input } from "@heroui/react";
import { Box, CheckCircle2, Cloud, Plus } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import { createModelApi, createModelVersionApi } from "../../core/api/evaluation";
import type { Locale, ModelSourceType } from "../../core/enums";
import type { ModelSummary } from "../../core/types/evaluation";

interface ModelsRegistryTabProps {
  workspaceId: string;
  locale: Locale;
  models: ModelSummary[];
  onChanged: () => Promise<void>;
}

export function ModelsRegistryTab({ workspaceId, locale, models, onChanged }: ModelsRegistryTabProps) {
  const isZh = locale === "zh-CN";
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create Model modal
  const [modelModal, setModelModal] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");

  // Create Model Version modal
  const [verTarget, setVerTarget] = useState<ModelSummary | null>(null);
  const [versionLabel, setVersionLabel] = useState("");
  const [sourceType, setSourceType] = useState<ModelSourceType>("managed_service");
  const [imageDigest, setImageDigest] = useState("");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [endpointVersion, setEndpointVersion] = useState("");
  const [note, setNote] = useState("");

  function openVersionModal(model: ModelSummary) {
    setError(null);
    setVerTarget(model);
    setVersionLabel(`v${model.versions.length + 1}.0`);
    setSourceType("managed_service");
    setImageDigest("");
    setEndpointUrl("");
    setEndpointVersion("");
    setNote("");
  }

  async function handleCreateModel() {
    if (!newName.trim()) return;
    setError(null);
    setNotice(null);
    const res = await createModelApi(workspaceId, { name: newName.trim(), description: newDesc.trim() });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create model");
      return;
    }
    setModelModal(false);
    setNewName("");
    setNewDesc("");
    setNotice(isZh ? `已注册待评测模型「${res.data.name}」` : `Registered model "${res.data.name}"`);
    await onChanged();
  }

  async function handleCreateVersion() {
    if (!verTarget || !versionLabel.trim()) return;
    setError(null);
    setNotice(null);
    const res = await createModelVersionApi(workspaceId, verTarget.id, {
      version_label: versionLabel.trim(),
      source_type: sourceType,
      image_digest: sourceType === "container_image" ? imageDigest.trim() || null : null,
      endpoint_url: sourceType !== "container_image" ? endpointUrl.trim() || null : null,
      endpoint_version: sourceType === "managed_service" ? endpointVersion.trim() || null : null,
      reproducibility_note: note.trim(),
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to register model version");
      return;
    }
    setVerTarget(null);
    setNotice(
      isZh
        ? `已为 ${verTarget.name} 注册版本 ${res.data.version_label}`
        : `Registered ${verTarget.name} ${res.data.version_label}`,
    );
    await onChanged();
  }

  const columns: TableColumnDef<ModelSummary>[] = [
    {
      key: "name",
      header: isZh ? "模型名称" : "Model",
      render: m => (
        <div>
          <div className="font-semibold text-[#1e1b2e]">{m.name}</div>
          <div className="text-xs text-[#64607a]">{m.description}</div>
        </div>
      ),
    },
    {
      key: "versions",
      header: isZh ? "已注册版本" : "Registered Versions",
      render: m =>
        m.versions.length === 0 ? (
          <span className="text-xs text-[#8e8aa6]">{isZh ? "暂无版本" : "No versions yet"}</span>
        ) : (
          <div className="flex flex-wrap gap-2">
            {m.versions.map(v => (
              <div
                key={v.id}
                className="flex items-center gap-1.5 rounded-lg border border-[#eceaf4] bg-[#faf9fc] px-2.5 py-1 text-xs"
              >
                {v.source_type === "container_image" ? (
                  <Box className="h-3.5 w-3.5 text-[#6366f1]" />
                ) : (
                  <Cloud className="h-3.5 w-3.5 text-[#6366f1]" />
                )}
                <span className="font-semibold text-[#1e1b2e]">{v.version_label}</span>
                <RecordId value={v.id} displayId={v.display_id} locale={locale} />
                <Chip
                  size="sm"
                  variant="soft"
                  color={
                    v.source_type === "container_image"
                      ? "accent"
                      : v.source_type === "managed_service"
                        ? "success"
                        : "warning"
                  }
                >
                  {v.source_type === "container_image"
                    ? isZh
                      ? "容器镜像"
                      : "Container"
                    : v.source_type === "managed_service"
                      ? isZh
                        ? "托管服务"
                        : "Managed API"
                      : isZh
                        ? "动态端点"
                        : "Dynamic Endpoint"}
                </Chip>
                <span className="font-mono text-[11px] text-[#64607a]">
                  {v.source_type === "container_image"
                    ? (v.image_digest ?? "—").slice(0, 24)
                    : v.endpoint_version || v.endpoint_url || "—"}
                </span>
              </div>
            ))}
          </div>
        ),
    },
    {
      key: "actions",
      header: isZh ? "操作" : "Actions",
      align: "right",
      render: m => (
        <Button size="sm" variant="secondary" onPress={() => openVersionModal(m)}>
          <Plus className="h-3.5 w-3.5" />
          {isZh ? "注册新版本" : "New Version"}
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-[#64607a]">
          {isZh
            ? "管理待评测模型与不可变版本标识（支持自托管权重镜像 Digest 或托管推理服务版本）。"
            : "Register candidate models and immutable version identifiers (self-hosted digests or managed inference endpoints)."}
        </p>
        <Button variant="primary" size="sm" onPress={() => setModelModal(true)}>
          <Plus className="h-4 w-4" />
          {isZh ? "注册模型" : "Register Model"}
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
        navigatorView="models"
        rows={models}
        rowKey={m => m.id}
        columns={columns}
        locale={locale}
        searchPlaceholder={isZh ? "搜索模型名称..." : "Search models..."}
        searchFilter={(m, q) =>
          m.name.toLowerCase().includes(q) || m.description.toLowerCase().includes(q)
        }
        emptyTitle={isZh ? "尚未注册模型" : "No models registered"}
        emptyDescription={
          isZh ? "点击「注册模型」添加待评测模型与版本。" : 'Click "Register Model" to add a model and version.'
        }
      />

      {/* Register Model Modal */}
      <ModalDialog
        open={modelModal}
        onClose={() => setModelModal(false)}
        title={isZh ? "注册待评测模型" : "Register Candidate Model"}
        footer={
          <>
            <Button variant="secondary" size="sm" onPress={() => setModelModal(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={!newName.trim()} onPress={() => void handleCreateModel()}>
              {isZh ? "注册模型" : "Register"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-[#64607a]">{isZh ? "模型名称" : "Model Name"}</label>
            <Input
              placeholder={isZh ? "例如：Whisper-Large-v3 / Qwen-Audio" : "e.g. Whisper-Large-v3"}
              value={newName}
              onChange={e => setNewName(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-[#64607a]">{isZh ? "模型简介" : "Description"}</label>
            <Input
              placeholder={isZh ? "可选说明" : "Optional description"}
              value={newDesc}
              onChange={e => setNewDesc(e.target.value)}
            />
          </div>
        </div>
      </ModalDialog>

      {/* Register Model Version Modal */}
      <ModalDialog
        open={Boolean(verTarget)}
        onClose={() => setVerTarget(null)}
        title={
          verTarget
            ? isZh
              ? `注册模型版本 · ${verTarget.name}`
              : `Register Model Version · ${verTarget.name}`
            : ""
        }
        footer={
          <>
            <Button variant="secondary" size="sm" onPress={() => setVerTarget(null)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!versionLabel.trim()}
              onPress={() => void handleCreateVersion()}
            >
              {isZh ? "确认注册" : "Register Version"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#64607a]">{isZh ? "版本号" : "Version Label"}</label>
              <Input value={versionLabel} onChange={e => setVersionLabel(e.target.value)} placeholder="v3.1" />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#64607a]">{isZh ? "部署来源" : "Source Type"}</label>
              <CedarSelect
                value={sourceType}
                onChange={v => setSourceType(v as ModelSourceType)}
                options={[
                  { value: "managed_service", label: isZh ? "托管推理服务 (Managed API)" : "Managed Service" },
                  { value: "container_image", label: isZh ? "自托管容器镜像 (Container Image)" : "Container Image" },
                  { value: "dynamic_endpoint", label: isZh ? "动态推理端点 (Dynamic Endpoint)" : "Dynamic Endpoint" },
                ]}
              />
            </div>
          </div>

          {sourceType === "container_image" ? (
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#64607a]">
                {isZh ? "镜像 / 权重 Digest（需包含 @sha256:）" : "Image / Artifact Digest (@sha256:...)"}
              </label>
              <Input
                className="font-mono text-xs"
                value={imageDigest}
                onChange={e => setImageDigest(e.target.value)}
                placeholder="registry.example.com/models/whisper@sha256:..."
              />
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "服务版本标识" : "Endpoint Version"}
                </label>
                <Input
                  value={endpointVersion}
                  onChange={e => setEndpointVersion(e.target.value)}
                  placeholder="whisper-v3-2026-12"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "推理地址（可选）" : "Endpoint URL (Optional)"}
                </label>
                <Input
                  value={endpointUrl}
                  onChange={e => setEndpointUrl(e.target.value)}
                  placeholder="https://inference.example.com/v1/audio"
                />
              </div>
            </div>
          )}

          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-[#64607a]">
              {isZh ? "可复现性说明（可选）" : "Reproducibility Note (Optional)"}
            </label>
            <Input
              value={note}
              onChange={e => setNote(e.target.value)}
              placeholder={isZh ? "例如：基于 ASR General Training v2 微调 3 epoch" : "e.g. Fine-tuned on Training v2"}
            />
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
