import { useEffect, useState } from "react";
import {
  createExportApi,
  fetchDatasetFolders,
  fetchDatasets,
  publishDatasetVersionApi,
} from "../../core/api/datasets";
import { DATASET_PURPOSES, EXPORT_FORMATS, type Locale } from "../../core/enums";
import type {
  DatasetFolder,
  DatasetSummary,
  DatasetVersionSummary,
  ExportRecordSummary,
} from "../../core/types/datasets";

interface DatasetsViewProps {
  workspaceId: string;
  locale: Locale;
  onBack: () => void;
}

const copy = {
  en: {
    back: "← Back to Workspace",
    title: "Datasets & Versions",
    allFolders: "All accessible folders",
    members: "members",
    publishTrain: "Publish Train Version",
    publishTest: "Publish Test Version",
    exportJsonl: "Export JSONL",
    download: "Download Artifact",
    empty: "No accessible datasets in this folder.",
  },
  "zh-CN": {
    back: "← 返回工作区",
    title: "数据集与冻结版本",
    allFolders: "全部有权限的目录",
    members: "条样本",
    publishTrain: "发布训练集版本",
    publishTest: "发布测试集版本",
    exportJsonl: "导出 JSONL",
    download: "下载导出包",
    empty: "当前目录下暂无可访问的数据集。",
  },
} as const;

export function DatasetsView({ workspaceId, locale, onBack }: DatasetsViewProps) {
  const t = copy[locale];
  const [folders, setFolders] = useState<DatasetFolder[]>([]);
  const [selectedFolder, setSelectedFolder] = useState<string>("");
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [published, setPublished] = useState<DatasetVersionSummary | null>(null);
  const [exported, setExported] = useState<ExportRecordSummary | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      const fRes = await fetchDatasetFolders(workspaceId);
      if (fRes.ok) setFolders(fRes.data);
    })();
  }, [workspaceId]);

  useEffect(() => {
    void (async () => {
      const dRes = await fetchDatasets(workspaceId, selectedFolder || undefined);
      if (dRes.ok) setDatasets(dRes.data.items);
    })();
  }, [workspaceId, selectedFolder]);

  async function handlePublish(datasetId: string, purpose: "train" | "test") {
    setErrorMsg(null);
    const res = await publishDatasetVersionApi(workspaceId, datasetId, purpose);
    if (res.ok) {
      setPublished(res.data);
      setExported(null);
    } else {
      setErrorMsg(res.error?.message ?? "Publish failed");
    }
  }

  async function handleExport(versionId: string) {
    setErrorMsg(null);
    const res = await createExportApi(workspaceId, versionId, "web-export", EXPORT_FORMATS.JSONL);
    if (res.ok) {
      setExported(res.data);
    } else {
      setErrorMsg(res.error?.message ?? "Export failed");
    }
  }

  return (
    <section className="workspace-shell">
      <div className="workspace-bar">
        <div className="header-actions">
          <button type="button" className="ghost-btn" onClick={onBack}>
            {t.back}
          </button>
          <h2>{t.title}</h2>
        </div>
        <select value={selectedFolder} onChange={e => setSelectedFolder(e.target.value)}>
          <option value="">{t.allFolders}</option>
          {folders.map(f => (
            <option key={f.id} value={f.id}>{f.name}</option>
          ))}
        </select>
      </div>

      {errorMsg && <p role="alert" className="auth-error">{errorMsg}</p>}

      {datasets.length === 0 ? (
        <p className="muted">{t.empty}</p>
      ) : (
        <div className="module-grid">
          {datasets.map(ds => (
            <div key={ds.id} className="module-card">
              <strong>{ds.name}</strong>
              <span className="muted">{ds.member_count} {t.members}</span>
              <code>{ds.template_id.slice(0, 8)}</code>
              <div className="header-actions">
                <button
                  type="button"
                  className="ghost-btn"
                  onClick={() => void handlePublish(ds.id, DATASET_PURPOSES.TRAIN)}
                >
                  {t.publishTrain}
                </button>
                <button
                  type="button"
                  className="primary-btn"
                  onClick={() => void handlePublish(ds.id, DATASET_PURPOSES.TEST)}
                >
                  {t.publishTest}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {published && (
        <div className="auth-card">
          <strong>v{published.version_number} ({published.purpose}) · {published.member_count} {t.members}</strong>
          <code>manifest: {published.manifest_digest}</code>
          <div className="header-actions">
            <button type="button" className="primary-btn" onClick={() => void handleExport(published.id)}>
              {t.exportJsonl}
            </button>
            {exported?.download_url && (
              <a className="download" href={exported.download_url}>
                {t.download}
              </a>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
