import { useEffect, useState } from "react";
import { Button, Input } from "@heroui/react";
import { FolderInput, Layers, ShieldAlert } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import type { DatasetPurpose, Locale } from "../../core/enums";
import type {
  DatasetFolder,
  DatasetSummary,
  DatasetVersionListItem,
} from "../../core/types/datasets";

interface PublishVersionModalProps {
  open: boolean;
  dataset: DatasetSummary | null;
  initialPurpose: DatasetPurpose;
  existingVersions: DatasetVersionListItem[];
  failure: string | null;
  pending: { id: string; key: string }[];
  locale: Locale;
  busy: boolean;
  onClose: () => void;
  onConfirm: (payload: {
    datasetId: string;
    purpose: DatasetPurpose;
    splitBatchId: string | null;
    parentVersionId: string | null;
  }) => Promise<void>;
}

export function PublishDatasetVersionModal({
  open,
  dataset,
  initialPurpose,
  existingVersions,
  failure,
  pending,
  locale,
  busy,
  onClose,
  onConfirm,
}: PublishVersionModalProps) {
  const isZh = locale === "zh-CN";
  const [purpose, setPurpose] = useState<DatasetPurpose>(initialPurpose);
  const [splitBatchId, setSplitBatchId] = useState("");
  const [parentVersionId, setParentVersionId] = useState("");

  const latestVersionId = existingVersions[0]?.id ?? "";
  useEffect(() => {
    if (!open) return;
    setPurpose(initialPurpose);
    setSplitBatchId("");
    setParentVersionId(latestVersionId);
  }, [open, initialPurpose, latestVersionId]);

  return (
    <ModalDialog
      open={open && Boolean(dataset)}
      title={
        isZh
          ? `发布冻结版本 · ${dataset?.name ?? ""}`
          : `Publish Frozen Version · ${dataset?.name ?? ""}`
      }
      subtitle={
        isZh
          ? "冻结当前已回归样本并生成不可变 SHA-256 清单摘要；填写 split_batch_id 可启用 train/test 样本防泄漏校验。"
          : "Freeze regressed members with an immutable SHA-256 manifest digest; optionally set split_batch_id to guard against train/test overlap."
      }
      onClose={onClose}
      footer={
        <>
          <Button size="sm" variant="ghost" onPress={onClose} isDisabled={busy}>
            {isZh ? "取消" : "Cancel"}
          </Button>
          <Button
            size="sm"
            variant="primary"
            isDisabled={busy || !dataset}
            onPress={() => {
              if (!dataset) return;
              void onConfirm({
                datasetId: dataset.id,
                purpose,
                splitBatchId: splitBatchId.trim() || null,
                parentVersionId: parentVersionId || null,
              });
            }}
          >
            <Layers className="h-3.5 w-3.5" />
            {isZh ? "确认发布版本" : "Publish Version"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {failure && <div role="alert" className="rounded-lg border border-amber-300 p-3">
          <p>{failure}</p>
          <ul className="max-h-48 overflow-auto">
            {dataset && pending.map(sample => <li key={sample.id}>
              <a className="underline" target="_blank" rel="noreferrer"
                href={`/datasets?datasetId=${dataset.id}&itemId=${sample.id}`}>{sample.key}</a>
            </li>)}
          </ul>
        </div>}
        <div className="space-y-1">
          <label className="text-xs font-semibold text-cedar-muted">
            {isZh ? "版本用途 (Purpose)" : "Purpose"}
          </label>
          <CedarSelect
            className="w-full"
            value={purpose}
            onChange={v => setPurpose(v as DatasetPurpose)}
            options={[
              { value: "train", label: isZh ? "训练集 (TRAIN)" : "Training Set (TRAIN)" },
              { value: "test", label: isZh ? "测试集 (TEST)" : "Test / Eval Set (TEST)" },
            ]}
          />
        </div>

        <div className="space-y-1">
          <label className="text-xs font-semibold text-cedar-muted">
            {isZh ? "拆分保护批次 ID (split_batch_id，可选)" : "Split Protection Batch ID (split_batch_id, optional)"}
          </label>
          <Input
            value={splitBatchId}
            onChange={e => setSplitBatchId(e.target.value)}
            placeholder={isZh ? "例如：asr-split-2026-q1" : "e.g. asr-split-2026-q1"}
            className="w-full"
          />
          <p className="flex items-start gap-1.5 text-[11px] text-cedar-muted">
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" />
            <span>
              {isZh
                ? "同一 split_batch_id 下的 train 与 test 版本会自动校验样本无交集，防止数据泄漏。"
                : "Versions sharing the same split_batch_id are checked to guarantee zero sample overlap between train and test splits."}
            </span>
          </p>
        </div>

        <div className="space-y-1">
          <label className="text-xs font-semibold text-cedar-muted">
            {isZh ? "父版本血缘 (parent_version_id，可选)" : "Parent Version (parent_version_id, optional)"}
          </label>
          <CedarSelect
            className="w-full"
            value={parentVersionId}
            onChange={setParentVersionId}
            placeholder={isZh ? "无父版本（独立初始版本）" : "None (root version)"}
            options={existingVersions.map(v => ({
              value: v.id,
              label: `${v.version_label.toUpperCase()} (${v.purpose.toUpperCase()} · ${v.member_count} samples)`,
            }))}
          />
        </div>
      </div>
    </ModalDialog>
  );
}

interface MoveFolderModalProps {
  open: boolean;
  folder: DatasetFolder | null;
  folders: DatasetFolder[];
  getFolderPath: (folderId: string) => string;
  locale: Locale;
  busy: boolean;
  onClose: () => void;
  onConfirm: (folderId: string, newParentId: string | null) => Promise<void>;
}

export function MoveFolderModal({
  open,
  folder,
  folders,
  getFolderPath,
  locale,
  busy,
  onClose,
  onConfirm,
}: MoveFolderModalProps) {
  const isZh = locale === "zh-CN";
  const [targetParentId, setTargetParentId] = useState("");

  useEffect(() => {
    if (!open || !folder) return;
    setTargetParentId(folder.parent_id ?? "");
  }, [open, folder]);

  // Exclude self and descendants to prevent cycles
  const invalidIds = new Set<string>();
  if (folder) {
    invalidIds.add(folder.id);
    let added = true;
    while (added) {
      added = false;
      for (const candidate of folders) {
        if (candidate.parent_id && invalidIds.has(candidate.parent_id) && !invalidIds.has(candidate.id)) {
          invalidIds.add(candidate.id);
          added = true;
        }
      }
    }
  }

  return (
    <ModalDialog
      open={open && Boolean(folder)}
      title={isZh ? `移动目录 · ${folder?.name ?? ""}` : `Move Folder · ${folder?.name ?? ""}`}
      subtitle={
        isZh
          ? "调整目录在工作区目录树中的父级位置；留空则移动至顶层根目录。"
          : "Choose a new parent folder, or leave empty to move to the workspace root."
      }
      onClose={onClose}
      footer={
        <>
          <Button size="sm" variant="ghost" onPress={onClose} isDisabled={busy}>
            {isZh ? "取消" : "Cancel"}
          </Button>
          <Button
            size="sm"
            variant="primary"
            isDisabled={busy || !folder}
            onPress={() => {
              if (!folder) return;
              void onConfirm(folder.id, targetParentId || null);
            }}
          >
            <FolderInput className="h-3.5 w-3.5" />
            {isZh ? "确认移动" : "Move Folder"}
          </Button>
        </>
      }
    >
      <div className="space-y-1.5">
        <label className="text-xs font-semibold text-cedar-muted">
          {isZh ? "目标父目录" : "Target Parent Folder"}
        </label>
        <CedarSelect
          className="w-full"
          value={targetParentId}
          onChange={setTargetParentId}
          placeholder={isZh ? "根目录（顶层）" : "Root (Top-level)"}
          options={folders
            .filter(f => !invalidIds.has(f.id))
            .map(f => ({ value: f.id, label: getFolderPath(f.id) }))}
        />
      </div>
    </ModalDialog>
  );
}

interface MoveDatasetModalProps {
  open: boolean;
  dataset: DatasetSummary | null;
  folders: DatasetFolder[];
  getFolderPath: (folderId: string) => string;
  locale: Locale;
  busy: boolean;
  onClose: () => void;
  onConfirm: (datasetId: string, targetFolderId: string) => Promise<void>;
}

export function MoveDatasetModal({
  open,
  dataset,
  folders,
  getFolderPath,
  locale,
  busy,
  onClose,
  onConfirm,
}: MoveDatasetModalProps) {
  const isZh = locale === "zh-CN";
  const [targetFolderId, setTargetFolderId] = useState("");

  useEffect(() => {
    if (!open || !dataset) return;
    const other = folders.find(f => f.id !== dataset.folder_id);
    setTargetFolderId(other?.id ?? dataset.folder_id);
  }, [open, dataset, folders]);

  return (
    <ModalDialog
      open={open && Boolean(dataset)}
      title={isZh ? `移动数据集 · ${dataset?.name ?? ""}` : `Move Dataset · ${dataset?.name ?? ""}`}
      subtitle={
        isZh
          ? "将数据集迁移到另一个目录，访问权限将自动遵循目标目录的 ACL 配置。"
          : "Move this dataset into another folder; access control will follow the target folder ACL."
      }
      onClose={onClose}
      footer={
        <>
          <Button size="sm" variant="ghost" onPress={onClose} isDisabled={busy}>
            {isZh ? "取消" : "Cancel"}
          </Button>
          <Button
            size="sm"
            variant="primary"
            isDisabled={busy || !dataset || !targetFolderId || targetFolderId === dataset.folder_id}
            onPress={() => {
              if (!dataset || !targetFolderId) return;
              void onConfirm(dataset.id, targetFolderId);
            }}
          >
            <FolderInput className="h-3.5 w-3.5" />
            {isZh ? "确认移动" : "Move Dataset"}
          </Button>
        </>
      }
    >
      <div className="space-y-1.5">
        <label className="text-xs font-semibold text-cedar-muted">
          {isZh ? "目标目录" : "Destination Folder"}
        </label>
        <CedarSelect
          className="w-full"
          value={targetFolderId}
          onChange={setTargetFolderId}
          options={folders.map(f => ({
            value: f.id,
            label: `${getFolderPath(f.id)}${f.id === dataset?.folder_id ? (isZh ? "（当前）" : " (current)") : ""}`,
          }))}
        />
      </div>
    </ModalDialog>
  );
}
