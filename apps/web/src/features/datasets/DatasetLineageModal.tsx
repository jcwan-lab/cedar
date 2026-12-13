import { useEffect, useState } from "react";
import { Button, Chip } from "@heroui/react";
import { ArrowRight, Download, ExternalLink, FlaskConical, FolderTree, GitBranch, Layers } from "lucide-react";
import { ModalDialog } from "../../components/ModalSheet";
import { fetchDatasetVersionLineage } from "../../core/api/datasets";
import type { Locale } from "../../core/enums";
import type { DatasetVersionLineage, DatasetVersionListItem } from "../../core/types/datasets";

interface DatasetLineageModalProps {
  workspaceId: string;
  version: DatasetVersionListItem | null;
  locale: Locale;
  onClose: () => void;
}

export function DatasetLineageModal({ workspaceId, version, locale, onClose }: DatasetLineageModalProps) {
  const isZh = locale === "zh-CN";
  const [lineage, setLineage] = useState<DatasetVersionLineage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!version) {
      setLineage(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    void fetchDatasetVersionLineage(workspaceId, version.id).then(res => {
      if (cancelled) return;
      setLoading(false);
      if (res.ok) setLineage(res.data);
      else setError(res.error?.message ?? "Failed to load lineage");
    });
    return () => {
      cancelled = true;
    };
  }, [workspaceId, version]);

  return (
    <ModalDialog
      open={Boolean(version)}
      onClose={onClose}
      title={
        version
          ? isZh
            ? `数据血缘追踪 · ${version.dataset_name} ${version.version_label}`
            : `Data Lineage · ${version.dataset_name} ${version.version_label}`
          : ""
      }
      subtitle={
        lineage
          ? `${lineage.folder_path} · SHA-256 ${lineage.manifest_digest.slice(0, 16)}…${
              lineage.split_batch_id ? ` · split:${lineage.split_batch_id}` : ""
            }`
          : undefined
      }
      maxWidthClass="max-w-3xl"
      footer={
        <Button variant="secondary" size="sm" onPress={onClose}>
          {isZh ? "关闭" : "Close"}
        </Button>
      }
    >
      {loading && (
        <div className="py-8 text-center text-sm text-cedar-muted">
          {isZh ? "正在追踪跨模块血缘关系…" : "Tracing cross-module provenance…"}
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {lineage && !loading && (
        <div className="space-y-6">
          {/* 1. Dataset Version Derivation Chain */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              <GitBranch className="h-3.5 w-3.5 text-cedar-primary" />
              {isZh ? "版本派生链（Dataset Versions）" : "Version Derivation Chain"}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {lineage.derivation_chain.map((node, idx) => (
                <div key={node.version_id} className="flex items-center gap-2">
                  <a
                    href={`/datasets?versionId=${encodeURIComponent(node.version_id)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    title={isZh ? "在新标签页打开该数据版本" : "Open this dataset version in new tab"}
                    className={`group block rounded-xl border px-3 py-2 text-xs transition-colors hover:border-cedar-primary ${
                      node.is_current
                        ? "border-cedar-primary bg-cedar-primary-soft shadow-xs"
                        : "border-cedar-separator bg-cedar-bg hover:bg-cedar-primary-soft/30"
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-cedar-ink group-hover:text-cedar-primary-hover">
                        {node.version_label}
                      </span>
                      <Chip size="sm" variant="soft" color={node.purpose === "test" ? "success" : "warning"}>
                        {node.purpose.toUpperCase()}
                      </Chip>
                      {node.is_current && (
                        <Chip size="sm" variant="soft" color="accent">
                          {isZh ? "当前" : "Current"}
                        </Chip>
                      )}
                      <ExternalLink className="h-3 w-3 text-cedar-subtle group-hover:text-cedar-primary" />
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-cedar-muted">
                      {node.member_count} {isZh ? "样本" : "samples"} · {node.manifest_digest.slice(0, 12)}…
                    </div>
                  </a>
                  {idx < lineage.derivation_chain.length - 1 && (
                    <ArrowRight className="h-4 w-4 text-cedar-subtle shrink-0" />
                  )}
                </div>
              ))}
            </div>
          </section>

          {/* 2. Upstream Cross-Module Provenance (Project -> Batch -> Revisions -> Dataset) */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              <FolderTree className="h-3.5 w-3.5 text-cedar-primary" />
              {isZh
                ? `上游跨模块来源（Project → Batch → 修订链，共 ${lineage.upstream_sources.length} 条）`
                : `Upstream Provenance (Project → Batch → Revision Chain, ${lineage.upstream_sources.length} items)`}
            </div>
            <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
              {lineage.upstream_sources.map(src => (
                <div
                  key={`${src.source_item_id}-${src.accepted_revision_id}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cedar-separator bg-white px-3.5 py-2.5 text-xs"
                >
                  <div className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold text-cedar-ink">{src.stable_sample_key}</span>
                      <ArrowRight className="h-3 w-3 text-cedar-subtle" />
                      <Chip size="sm" variant="soft">
                        {src.project_name}
                      </Chip>
                      <Chip size="sm" variant="soft" color="accent">
                        {src.batch_name}
                      </Chip>
                    </div>
                    <div className="font-mono text-[11px] text-cedar-muted">
                      sample:{src.sample_digest.slice(0, 12)}… · rev:{src.accepted_revision_id.slice(0, 8)}
                    </div>
                  </div>
                  <Chip size="sm" variant="soft" color={src.revision_chain.length > 1 ? "warning" : "success"}>
                    {isZh ? `${src.revision_chain.length} 次修订` : `${src.revision_chain.length} rev(s)`}
                  </Chip>
                </div>
              ))}
            </div>
          </section>

          {/* 3. Downstream Consumption: Exports & Argo Evaluations */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <section className="space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                <Layers className="h-3.5 w-3.5 text-cedar-primary" />
                {isZh
                  ? `下游训练导出 (${lineage.downstream_exports.length})`
                  : `Downstream Exports (${lineage.downstream_exports.length})`}
              </div>
              {lineage.downstream_exports.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#dcd8ec] px-3 py-4 text-center text-xs text-cedar-subtle">
                  {isZh ? "暂无导出记录" : "No exports yet"}
                </div>
              ) : (
                <div className="space-y-2">
                  {lineage.downstream_exports.map(exp => (
                    <div
                      key={exp.id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-cedar-separator bg-cedar-bg px-3 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-semibold text-cedar-ink">{exp.recipe_name}</div>
                        <div className="font-mono text-[11px] text-cedar-muted">
                          {exp.export_format.toUpperCase()} · {exp.artifact_digest?.slice(0, 10) ?? "—"}
                        </div>
                      </div>
                      {exp.download_url && (
                        <a href={exp.download_url} target="_blank" rel="noreferrer">
                          <Button size="sm" variant="secondary">
                            <Download className="h-3 w-3" />
                          </Button>
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                <FlaskConical className="h-3.5 w-3.5 text-cedar-primary" />
                {isZh
                  ? `下游 Argo 评测 (${lineage.downstream_evaluations.length})`
                  : `Downstream Evaluations (${lineage.downstream_evaluations.length})`}
              </div>
              {lineage.downstream_evaluations.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#dcd8ec] px-3 py-4 text-center text-xs text-cedar-subtle">
                  {isZh ? "暂无评测记录" : "No evaluations yet"}
                </div>
              ) : (
                <div className="space-y-2">
                  {lineage.downstream_evaluations.map(ev => (
                    <a
                      key={ev.run_id}
                      href={`/evaluations?runId=${encodeURIComponent(ev.run_id)}&tab=outputs`}
                      target="_blank"
                      rel="noopener noreferrer"
                      title={isZh ? "在新标签页打开评测报告" : "Open evaluation report in new tab"}
                      className="group block rounded-xl border border-cedar-separator bg-cedar-bg px-3 py-2 text-xs space-y-1 transition-colors hover:border-cedar-primary hover:bg-cedar-primary-soft/30"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1 truncate font-semibold text-cedar-ink group-hover:text-cedar-primary-hover">
                          <span className="truncate">{ev.model_label}</span>
                          <ExternalLink className="h-3 w-3 shrink-0 text-cedar-subtle group-hover:text-cedar-primary" />
                        </span>
                        <Chip size="sm" variant="soft" color={ev.status === "succeeded" ? "success" : "warning"}>
                          {ev.status}
                        </Chip>
                      </div>
                      <div className="text-[11px] text-cedar-muted">{ev.runner_label}</div>
                      {ev.metrics.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {ev.metrics.map((m, i) => (
                            <Chip key={i} size="sm" variant="soft" color="accent">
                              {m.name}: {m.value}
                              {m.unit ?? ""}
                            </Chip>
                          ))}
                        </div>
                      )}
                    </a>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      )}
    </ModalDialog>
  );
}
