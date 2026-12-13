import { useEffect, useMemo, useState } from "react";
import { Button, Chip } from "@heroui/react";
import {
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  Copy,
  Database,
  FolderKanban,
  GitCompareArrows,
  Layers,
} from "lucide-react";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import { fetchDatasetItemLineage } from "../../core/api/datasets";
import type { Locale } from "../../core/enums";
import type {
  DatasetItemLineage,
  ItemMembershipHistoryEntry,
  MemberDiffStatus,
  VersionMemberDiffItem,
} from "../../core/types/datasets";

interface DatasetItemDetailModalProps {
  workspaceId: string;
  datasetId: string;
  versionLabel: string;
  item: VersionMemberDiffItem | null;
  locale: Locale;
  onClose: () => void;
}

type DetailTab = "preview" | "lineage" | "raw";

function diffChipColor(status: MemberDiffStatus): "success" | "warning" | "default" {
  if (status === "added") return "success";
  if (status === "modified") return "warning";
  return "default";
}

function stringifyValue(val: unknown): string {
  if (val === undefined) return "—";
  if (typeof val === "string") return val;
  return JSON.stringify(val, null, 2);
}

export function DatasetItemDetailModal({
  workspaceId,
  datasetId,
  versionLabel,
  item,
  locale,
  onClose,
}: DatasetItemDetailModalProps) {
  const isZh = locale === "zh-CN";
  const [tab, setTab] = useState<DetailTab>("lineage");
  const [lineage, setLineage] = useState<DatasetItemLineage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [showCompare, setShowCompare] = useState(false);
  const [usageOpen, setUsageOpen] = useState(true);
  const [sourcesOpen, setSourcesOpen] = useState(true);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!item) {
      setLineage(null);
      setSelectedIds([]);
      setShowCompare(false);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setTab("lineage");
    setSelectedIds([]);
    setShowCompare(false);

    void fetchDatasetItemLineage(workspaceId, datasetId, item.source_item_id).then(res => {
      if (cancelled) return;
      setLoading(false);
      if (res.ok) setLineage(res.data);
      else setError(res.error?.message ?? "Failed to load item lineage");
    });
    return () => {
      cancelled = true;
    };
  }, [workspaceId, datasetId, item]);

  const currentMembership = useMemo<ItemMembershipHistoryEntry | null>(() => {
    if (!lineage || !item) return null;
    return (
      lineage.memberships.find(m => m.membership_id === item.membership_id) ??
      lineage.memberships[lineage.memberships.length - 1] ??
      null
    );
  }, [lineage, item]);

  const comparePair = useMemo<[ItemMembershipHistoryEntry, ItemMembershipHistoryEntry] | null>(() => {
    if (!lineage || selectedIds.length !== 2) return null;
    const found = lineage.memberships.filter(m => selectedIds.includes(m.membership_id));
    if (found.length !== 2) return null;
    return [found[0], found[1]];
  }, [lineage, selectedIds]);

  const diffKeys = useMemo(() => {
    if (!comparePair) return [];
    const [a, b] = comparePair;
    const keys = new Set([...Object.keys(a.annotation_payload), ...Object.keys(b.annotation_payload)]);
    return Array.from(keys).sort();
  }, [comparePair]);

  function toggleSelect(membershipId: string) {
    setSelectedIds(prev => {
      if (prev.includes(membershipId)) {
        setShowCompare(false);
        return prev.filter(id => id !== membershipId);
      }
      if (prev.length >= 2) {
        return [prev[1], membershipId];
      }
      return [...prev, membershipId];
    });
  }

  if (!item) return null;

  return (
    <div className="space-y-5">
      {/* Full-Page Header with Back Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cedar-border bg-cedar-surface px-5 py-4">
        <div className="flex items-center gap-3 min-w-0">
          <Button size="sm" variant="secondary" onPress={onClose}>
            <ArrowLeft className="h-4 w-4" />
            {isZh ? "返回版本成员列表" : "Back to Version Members"}
          </Button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate font-mono text-sm font-bold text-cedar-ink">{item.stable_sample_key}</h1>
              <Chip size="sm" variant="soft" color={diffChipColor(item.diff_status)}>
                {item.diff_status.toUpperCase()}
              </Chip>
              <Chip size="sm" variant="soft" color="accent">
                {versionLabel.toUpperCase()}
              </Chip>
            </div>
            <p className="text-xs text-cedar-muted">
              Membership {item.membership_id.slice(0, 8)} · Item {item.source_item_id.slice(0, 8)}
            </p>
          </div>
        </div>
      </div>

      {/* Full-Page Top Tab Switcher */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-2xl border border-cedar-border bg-cedar-surface p-1.5">
        {(
          [
            ["preview", isZh ? "内容预览 (Content Preview)" : "Content Preview"],
            ["lineage", isZh ? "成员与血缘对比 (Membership & Lineage)" : "Membership & Lineage"],
            ["raw", isZh ? "原始载荷 (Raw Payload)" : "Raw Payload"],
          ] as [DetailTab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`rounded-xl px-4 py-2 text-xs font-semibold transition-all ${
              tab === key
                ? "bg-cedar-primary text-white shadow-xs"
                : "text-cedar-muted hover:bg-cedar-surface-muted hover:text-cedar-ink"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {loading && (
        <div className="py-10 text-center text-sm text-cedar-muted">
          {isZh ? "正在加载该样本的版本血缘与内容…" : "Loading item membership history & lineage…"}
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      {!loading && lineage && item && tab === "preview" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-bg p-4">
            <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "输入样本内容（Input Payload）" : "Input Payload"}
            </div>
            <StructuredFields data={lineage.input_payload} />
          </div>
          <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-surface-subtle p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                {isZh ? `当前版本标注结果（${versionLabel.toUpperCase()}）` : `Annotation Payload (${versionLabel.toUpperCase()})`}
              </span>
              <Chip size="sm" variant="soft" color={diffChipColor(item.diff_status)}>
                {item.diff_status.toUpperCase()}
              </Chip>
            </div>
            <StructuredFields data={currentMembership?.annotation_payload ?? {}} />
          </div>
        </div>
      )}

      {!loading && lineage && item && tab === "lineage" && (
        <div className="space-y-5">
          {/* Membership details & lineage two-column panel (matching Fig 4) */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Left: Immutable Membership */}
            <div className="lg:col-span-5 rounded-xl border border-cedar-border bg-cedar-surface p-4 space-y-3">
              <div className="text-xs font-semibold text-cedar-ink">
                {isZh ? "不可变成员快照（Immutable Membership）" : "Immutable Membership"}
              </div>
              <dl className="grid grid-cols-[110px_1fr] gap-y-2.5 text-xs">
                <dt className="text-cedar-muted">Item ID</dt>
                <dd className="font-mono text-cedar-ink break-all">{item.source_item_id}</dd>
                <dt className="text-cedar-muted">Membership ID</dt>
                <dd className="font-mono text-cedar-ink break-all">{item.membership_id}</dd>
                <dt className="text-cedar-muted">Item Kind</dt>
                <dd className="font-medium text-cedar-ink">dataset_items</dd>
                <dt className="text-cedar-muted">Role</dt>
                <dd className="font-medium text-cedar-ink">primary</dd>
                <dt className="text-cedar-muted">Member Key</dt>
                <dd className="font-mono text-cedar-ink break-all">{item.stable_sample_key}</dd>
                <dt className="text-cedar-muted">Content Hash</dt>
                <dd className="font-mono text-[11px] text-cedar-ink break-all">{item.sample_digest}</dd>
                <dt className="text-cedar-muted">Input Digest</dt>
                <dd className="font-mono text-[11px] text-cedar-muted break-all">{item.input_artifact_digest}</dd>
              </dl>
            </div>

            {/* Right: Membership Lineage + Select 2 to Compare */}
            <div className="lg:col-span-7 rounded-xl border border-cedar-border bg-cedar-surface p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-cedar-ink">
                    {isZh ? "版本成员血缘（Membership Lineage）" : "Membership Lineage"}
                  </span>
                  <span className="text-[11px] text-cedar-subtle">
                    {isZh ? "勾选任意 2 个版本即可对比" : "Select two memberships to compare"}
                  </span>
                </div>

                <div className="space-y-2 max-h-[260px] overflow-y-auto pr-1">
                  {lineage.memberships.map(m => {
                    const checked = selectedIds.includes(m.membership_id);
                    const isCurrent = m.membership_id === item.membership_id;
                    return (
                      <label
                        key={m.membership_id}
                        className={`flex items-start gap-3 rounded-xl border p-3 cursor-pointer transition-colors ${
                          checked
                            ? "border-cedar-primary bg-cedar-primary-soft/60"
                            : "border-cedar-separator bg-cedar-bg hover:border-cedar-field-border-hover"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleSelect(m.membership_id)}
                          className="mt-1 h-3.5 w-3.5 accent-indigo-600 rounded"
                        />
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5 text-xs">
                            <span className="font-semibold text-cedar-ink">{m.version_label.toUpperCase()}</span>
                            <Chip size="sm" variant="soft" color={diffChipColor(m.diff_status)}>
                              {m.diff_status.toUpperCase()}
                            </Chip>
                            <span className="font-mono text-[11px] text-cedar-muted">
                              Membership {m.membership_id.slice(0, 8)}
                            </span>
                            {isCurrent && (
                              <Chip size="sm" variant="soft" color="accent">
                                {isZh ? "当前" : "Current"}
                              </Chip>
                            )}
                          </div>
                          <div className="font-mono text-[11px] text-cedar-muted truncate">{m.sample_digest}</div>
                          <div className="text-[11px] text-cedar-subtle">
                            Dataset: {lineage.dataset_name} · Version {m.version_label.toUpperCase()} ·{" "}
                            {new Date(m.created_at).toLocaleString()}
                          </div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div className="flex items-center justify-between border-t border-cedar-separator pt-3">
                <span className="text-xs text-cedar-muted">
                  {isZh ? `已选 ${selectedIds.length} / 2 个版本` : `${selectedIds.length} of 2 selected`}
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="ghost"
                    isDisabled={selectedIds.length === 0}
                    onPress={() => {
                      setSelectedIds([]);
                      setShowCompare(false);
                    }}
                  >
                    {isZh ? "清空" : "Clear"}
                  </Button>
                  <Button
                    size="sm"
                    variant="primary"
                    isDisabled={selectedIds.length !== 2}
                    onPress={() => setShowCompare(true)}
                  >
                    <GitCompareArrows className="h-3.5 w-3.5" />
                    {isZh ? "对比差异" : "Compare"}
                  </Button>
                </div>
              </div>
            </div>
          </div>

          {/* Side-by-side Diff Comparison Panel */}
          {showCompare && comparePair && (
            <div className="rounded-xl border border-cedar-primary/40 bg-cedar-surface-subtle p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-semibold text-cedar-ink">
                  <GitCompareArrows className="h-4 w-4 text-cedar-primary" />
                  <span>
                    {isZh ? "版本内容对比：" : "Side-by-Side Comparison: "}
                    {comparePair[0].version_label.toUpperCase()} vs {comparePair[1].version_label.toUpperCase()}
                  </span>
                  {comparePair[0].sample_digest === comparePair[1].sample_digest ? (
                    <Chip size="sm" variant="soft" color="default">
                      {isZh ? "哈希完全一致" : "Identical Content Hash"}
                    </Chip>
                  ) : (
                    <Chip size="sm" variant="soft" color="warning">
                      {isZh ? "内容已变更" : "Content Modified"}
                    </Chip>
                  )}
                </div>
                <Button size="sm" variant="ghost" onPress={() => setShowCompare(false)}>
                  {isZh ? "收起对比" : "Hide Compare"}
                </Button>
              </div>

              <div className="overflow-x-auto rounded-lg border border-cedar-border bg-cedar-surface">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-cedar-separator bg-cedar-bg text-cedar-muted">
                      <th className="px-3 py-2 font-semibold w-40">{isZh ? "字段" : "Field"}</th>
                      <th className="px-3 py-2 font-semibold">
                        {comparePair[0].version_label.toUpperCase()} ({comparePair[0].sample_digest.slice(0, 12)})
                      </th>
                      <th className="px-3 py-2 font-semibold">
                        {comparePair[1].version_label.toUpperCase()} ({comparePair[1].sample_digest.slice(0, 12)})
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {diffKeys.length === 0 ? (
                      <tr>
                        <td colSpan={3} className="px-3 py-4 text-center text-cedar-subtle">
                          {isZh ? "两个版本均无标注载荷字段" : "No annotation payload fields in either version"}
                        </td>
                      </tr>
                    ) : (
                      diffKeys.map(k => {
                        const leftStr = stringifyValue(comparePair[0].annotation_payload[k]);
                        const rightStr = stringifyValue(comparePair[1].annotation_payload[k]);
                        const changed = leftStr !== rightStr;
                        return (
                          <tr
                            key={k}
                            className={`border-b border-cedar-separator last:border-b-0 ${
                              changed ? "bg-amber-50/60" : ""
                            }`}
                          >
                            <td className="px-3 py-2 font-mono font-medium text-cedar-ink align-top">
                              {k}
                              {changed && (
                                <span className="ml-1.5 rounded bg-amber-100 px-1 py-0.5 text-[10px] font-sans font-semibold text-amber-800">
                                  DIFF
                                </span>
                              )}
                            </td>
                            <td className="px-3 py-2 font-mono whitespace-pre-wrap break-all text-cedar-muted align-top">
                              {leftStr}
                            </td>
                            <td className="px-3 py-2 font-mono whitespace-pre-wrap break-all text-cedar-ink align-top">
                              {rightStr}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Collapsible: Item Usage & Lineage across datasets */}
          <div className="rounded-xl border border-cedar-border bg-cedar-surface">
            <button
              type="button"
              onClick={() => setUsageOpen(v => !v)}
              className="flex w-full items-center justify-between px-4 py-3 text-left"
            >
              <div className="flex items-center gap-2">
                {usageOpen ? (
                  <ChevronDown className="h-4 w-4 text-cedar-muted" />
                ) : (
                  <ChevronRight className="h-4 w-4 text-cedar-muted" />
                )}
                <Database className="h-4 w-4 text-cedar-primary" />
                <div>
                  <div className="text-xs font-semibold text-cedar-ink">
                    {isZh ? "跨数据集引用与血缘" : "Item Usage & Lineage"}
                  </div>
                  <div className="text-[11px] text-cedar-subtle">
                    {isZh ? "按数据集分组展示该样本被引用的所有冻结版本" : "References grouped by Dataset"}
                  </div>
                </div>
              </div>
              <Chip size="sm" variant="soft">
                {lineage.dataset_usages.length} {isZh ? "个数据集" : "Datasets"}
              </Chip>
            </button>
            {usageOpen && (
              <div className="border-t border-cedar-separator px-4 py-3 space-y-2">
                {lineage.dataset_usages.map(u => (
                  <div
                    key={u.dataset_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-cedar-bg px-3 py-2 text-xs"
                  >
                    <span className="font-semibold text-cedar-ink">{u.dataset_name}</span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {u.version_labels.map(lbl => (
                        <Chip key={lbl} size="sm" variant="soft" color="accent">
                          {lbl.toUpperCase()}
                        </Chip>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Collapsible: Project Sources */}
          <div className="rounded-xl border border-cedar-border bg-cedar-surface">
            <button
              type="button"
              onClick={() => setSourcesOpen(v => !v)}
              className="flex w-full items-center justify-between px-4 py-3 text-left"
            >
              <div className="flex items-center gap-2">
                {sourcesOpen ? (
                  <ChevronDown className="h-4 w-4 text-cedar-muted" />
                ) : (
                  <ChevronRight className="h-4 w-4 text-cedar-muted" />
                )}
                <FolderKanban className="h-4 w-4 text-cedar-primary" />
                <span className="text-xs font-semibold text-cedar-ink">
                  {isZh
                    ? `标注项目来源 (${lineage.project_sources.length})`
                    : `Project Sources (${lineage.project_sources.length})`}
                </span>
              </div>
              <Layers className="h-4 w-4 text-cedar-subtle" />
            </button>
            {sourcesOpen && (
              <div className="border-t border-cedar-separator px-4 py-3 space-y-2">
                {lineage.project_sources.length === 0 ? (
                  <div className="text-xs text-cedar-subtle">
                    {isZh ? "暂无上游项目来源记录" : "No upstream project sources recorded"}
                  </div>
                ) : (
                  lineage.project_sources.map(src => (
                    <div
                      key={src.revision_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-cedar-bg px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-semibold text-cedar-ink">{src.project_name}</span>
                        <span className="mx-1.5 text-cedar-subtle">/</span>
                        <span className="text-cedar-muted">{src.batch_name}</span>
                      </div>
                      <span className="font-mono text-[11px] text-cedar-muted">
                        Revisions ({src.revision_chain.length}): {src.revision_chain.map(r => r.slice(0, 8)).join(" → ")}
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {!loading && lineage && item && tab === "raw" && (
        <div className="space-y-3">
          <div className="flex justify-end">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                const payload = JSON.stringify(
                  {
                    source_item_id: lineage.source_item_id,
                    stable_sample_key: lineage.stable_sample_key,
                    input_payload: lineage.input_payload,
                    current_membership: currentMembership,
                  },
                  null,
                  2,
                );
                void navigator.clipboard.writeText(payload).then(() => {
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1500);
                });
              }}
            >
              <Copy className="h-3.5 w-3.5" />
              {copied ? (isZh ? "已复制" : "Copied") : isZh ? "复制 JSON" : "Copy JSON"}
            </Button>
          </div>
          <pre className="max-h-[65vh] overflow-auto rounded-xl border border-cedar-border bg-cedar-surface p-4 font-mono text-xs text-cedar-ink">
            {JSON.stringify(
              {
                source_item_id: lineage.source_item_id,
                stable_sample_key: lineage.stable_sample_key,
                input_payload: lineage.input_payload,
                current_membership: currentMembership,
              },
              null,
              2,
            )}
          </pre>
        </div>
      )}
    </div>
  );
}
