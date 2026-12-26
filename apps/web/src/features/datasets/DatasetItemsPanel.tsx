import { useEffect, useState } from "react";
import { Button } from "@heroui/react";
import { fetchItemPage } from "../../core/api/datasets";
import type { DatasetItemPage, DatasetVersionListItem } from "../../core/types/datasets";

interface Props {
  workspaceId: string;
  datasetId: string;
  version: DatasetVersionListItem | null;
  isZh: boolean;
  onSwitchToDraft?: () => void;
  onExport?: () => void;
}

export function DatasetItemsPanel({ workspaceId, datasetId, version, isZh, onSwitchToDraft, onExport }: Props) {
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<DatasetItemPage | null>(null);
  const [error, setError] = useState("");
  const limit = 25;
  const versionId = version?.id ?? null;
  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    void fetchItemPage(workspaceId, datasetId, versionId, limit, offset).then(res => {
      if (!active) return;
      if (res.ok) setData(res.data);
      else setError(res.error?.message ?? (isZh ? "读取失败" : "Unable to load samples"));
    }).catch(() => { if (active) setError(isZh ? "读取失败，请重新打开样本列表" : "Load failed. Reopen the sample list to retry."); });
    return () => { active = false; };
  }, [workspaceId, datasetId, versionId, offset, isZh]);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">{isZh ? "加载样本中…" : "Loading samples…"}</p>;
  return <section className="space-y-2 text-sm">
    <div className="flex flex-wrap items-center gap-3">
      <strong>{version?.version_label ?? (isZh ? "工作草稿" : "Working draft")}</strong>
      <span>{data.total} {isZh ? "条样本" : "samples"}</span>
      {onExport && <Button size="sm" onPress={onExport}>{isZh ? "导出此版本" : "Export version"}</Button>}
      {version && onSwitchToDraft && <Button size="sm" onPress={onSwitchToDraft}>{isZh ? "切回草稿" : "Switch to draft"}</Button>}
    </div>
    <ul className="divide-y divide-cedar-separator">{data.items.map(item => {
      const params = new URLSearchParams({ datasetId, itemId: item.source_item_id });
      if (versionId) params.set("versionId", versionId);
      return <li key={item.source_item_id} className="flex justify-between gap-4 py-2">
        <span>{item.stable_sample_key}{item.draft_version > 0 && <small> · {isZh ? "草稿" : "Draft"} v{item.draft_version}</small>}</span>
        <a className="text-cedar-primary underline" target="_blank" rel="noreferrer" href={`/datasets?${params}`}>
          {version ? (isZh ? "查看样本" : "View sample") : (isZh ? "编辑草稿" : "Edit draft")}
        </a>
      </li>;
    })}</ul>
    {data.total > limit && <nav className="flex items-center gap-3">
      <Button size="sm" isDisabled={offset === 0} onPress={() => setOffset(offset - limit)}>{isZh ? "上一页" : "Previous"}</Button>
      <span>{offset + 1}–{offset + data.items.length} / {data.total}</span>
      <Button size="sm" isDisabled={offset + limit >= data.total} onPress={() => setOffset(offset + limit)}>{isZh ? "下一页" : "Next"}</Button>
    </nav>}
  </section>;
}
