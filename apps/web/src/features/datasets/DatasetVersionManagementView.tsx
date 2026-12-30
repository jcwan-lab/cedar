import { matchesDisplayId, RecordId } from "../../components/RecordId";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Chip, Input } from "@heroui/react";
import {
  ArrowLeft,
  Check,
  Copy,
  Download,
  ExternalLink,
  Eye,
  GitBranch,
  GitCommitHorizontal,
  Pencil,
  Plus,
  Search,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { fetchDatasetItems, fetchDatasetVersionMembers } from "../../core/api/datasets";
import type { DatasetPurpose, Locale } from "../../core/enums";
import type {
  DatasetItemDetail,
  DatasetSummary,
  DatasetVersionListItem,
  DatasetVersionMembersPage,
  MemberDiffStatus,
  VersionMemberDiffItem,
} from "../../core/types/datasets";
import type { TemplateItem } from "../../core/types/templates";
import { DatasetItemCanvasView } from "./DatasetItemCanvasView";
import { DatasetItemDetailModal } from "./DatasetItemDetailModal";

const DRAFT_NODE_ID = "__draft__";

interface DatasetVersionManagementViewProps {
  onNavigatorVersion?: (id: string | null) => void;
  workspaceId: string;
  dataset: DatasetSummary;
  versions: DatasetVersionListItem[];
  templates: TemplateItem[];
  initialVersionId?: string | null;
  locale: Locale;
  onBack: () => void;
  onDeriveDraft?: (datasetId: string) => Promise<void>;
  onPublishVersion: (datasetId: string, purpose: DatasetPurpose) => Promise<void>;
  onExportVersion: (version: DatasetVersionListItem) => void;
}

type DiffFilter = "all" | MemberDiffStatus;

function diffChipColor(status: MemberDiffStatus): "success" | "warning" | "default" {
  if (status === "added") return "success";
  if (status === "modified") return "warning";
  return "default";
}

export function DatasetVersionManagementView({
  onNavigatorVersion,
  workspaceId,
  dataset,
  versions,
  templates,
  initialVersionId = null,
  locale,
  onBack,
  onDeriveDraft,
  onPublishVersion,
  onExportVersion,
}: DatasetVersionManagementViewProps) {
  const isZh = locale === "zh-CN";

  const datasetVersions = useMemo(
    () =>
      versions
        .filter(v => v.dataset_id === dataset.id)
        .sort((a, b) => b.version_number - a.version_number),
    [versions, dataset.id],
  );

  const hasDraft = dataset.has_draft || datasetVersions.length === 0;
  const headVersion = datasetVersions[0] ?? null;
  const [selectedVersionId, setSelectedVersionId] = useState<string>(
    initialVersionId && datasetVersions.some(v => v.id === initialVersionId)
      ? initialVersionId
      : hasDraft && !headVersion
        ? DRAFT_NODE_ID
        : (headVersion?.id ?? (hasDraft ? DRAFT_NODE_ID : "")),
  );
  useEffect(() => {
    onNavigatorVersion?.(datasetVersions.some(v => v.id === selectedVersionId) ? selectedVersionId : null);
    return () => onNavigatorVersion?.(null);
  }, [selectedVersionId, datasetVersions, onNavigatorVersion]);
  const [search, setSearch] = useState("");
  const [diffFilter, setDiffFilter] = useState<DiffFilter>("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [pageData, setPageData] = useState<DatasetVersionMembersPage | null>(null);
  const [draftItems, setDraftItems] = useState<DatasetItemDetail[]>([]);
  const [draftLoading, setDraftLoading] = useState(false);
  const [editingDraftItem, setEditingDraftItem] = useState<DatasetItemDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedDigest, setCopiedDigest] = useState(false);
  const [detailItem, setDetailItem] = useState<VersionMemberDiffItem | null>(null);

  useEffect(() => {
    if (selectedVersionId === DRAFT_NODE_ID) {
      if (!hasDraft && headVersion) {
        setSelectedVersionId(headVersion.id);
      }
      return;
    }
    if (!selectedVersionId) {
      if (headVersion) setSelectedVersionId(headVersion.id);
      else if (hasDraft) setSelectedVersionId(DRAFT_NODE_ID);
    } else if (!datasetVersions.some(v => v.id === selectedVersionId)) {
      setSelectedVersionId(headVersion?.id ?? (hasDraft ? DRAFT_NODE_ID : ""));
    }
  }, [datasetVersions, headVersion, hasDraft, selectedVersionId]);

  const isDraftSelected = selectedVersionId === DRAFT_NODE_ID && hasDraft;

  const selectedVersion = useMemo(
    () => (isDraftSelected ? null : (datasetVersions.find(v => v.id === selectedVersionId) ?? headVersion)),
    [isDraftSelected, datasetVersions, selectedVersionId, headVersion],
  );

  const loadDraftItems = useCallback(async () => {
    if (!hasDraft) {
      setDraftItems([]);
      return;
    }
    setDraftLoading(true);
    setError(null);
    const res = await fetchDatasetItems(workspaceId, dataset.id, null);
    setDraftLoading(false);
    if (res.ok) setDraftItems(res.data);
    else setError(res.error?.message ?? "Failed to load draft items");
  }, [workspaceId, dataset.id, hasDraft]);

  const loadMembers = useCallback(async () => {
    if (isDraftSelected) {
      setPageData(null);
      await loadDraftItems();
      return;
    }
    if (!selectedVersion) {
      setPageData(null);
      return;
    }
    setLoading(true);
    setError(null);
    const res = await fetchDatasetVersionMembers(workspaceId, selectedVersion.id, {
      search: search.trim() || undefined,
      diffStatus: diffFilter === "all" ? undefined : diffFilter,
      limit: pageSize,
      offset: (page - 1) * pageSize,
    });
    setLoading(false);
    if (res.ok) setPageData(res.data);
    else setError(res.error?.message ?? "Failed to load version members");
  }, [isDraftSelected, loadDraftItems, workspaceId, selectedVersion, search, diffFilter, page, pageSize]);

  useEffect(() => {
    void loadMembers();
  }, [loadMembers]);

  const totalPages = Math.max(1, Math.ceil((pageData?.total ?? 0) / pageSize));
  const filteredDraftItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return draftItems;
    return draftItems.filter(
      item =>
        matchesDisplayId(item.display_id, q) ||
        item.stable_sample_key.toLowerCase().includes(q) ||
        item.source_item_id.toLowerCase().includes(q),
    );
  }, [draftItems, search]);

  // Inline Draft Item Editor (protected by cross-tab mutex + server row lock & CAS)
  if (editingDraftItem) {
    const tpl = templates.find(t => t.id === dataset.template_id) ?? null;
    return (
      <DatasetItemCanvasView
        workspaceId={workspaceId}
        dataset={dataset}
        versionId={null}
        item={editingDraftItem}
        template={tpl}
        locale={locale}
        editorSource={isZh ? "版本管理页草稿编辑器" : "Version Management Draft Editor"}
        onBack={() => {
          setEditingDraftItem(null);
          void loadDraftItems();
        }}
        onItemUpdated={updated => {
          setEditingDraftItem(updated);
          setDraftItems(prev => prev.map(i => (i.source_item_id === updated.source_item_id ? updated : i)));
        }}
      />
    );
  }

  // Full-Page Item Details & Lineage Compare View
  if (detailItem) {
    return (
      <DatasetItemDetailModal
        workspaceId={workspaceId}
        datasetId={dataset.id}
        versionLabel={pageData?.version_label ?? selectedVersion?.version_label ?? ""}
        item={detailItem}
        locale={locale}
        onClose={() => setDetailItem(null)}
      />
    );
  }

  return (
    <div id={"nav-target-"+selectedVersionId} className="space-y-5">
      {/* Breadcrumb & Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button size="sm" variant="secondary" onPress={onBack}>
            <ArrowLeft className="h-4 w-4" />
            {isZh ? "返回数据集列表" : "Back to Datasets"}
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-cedar-primary" />
              <h1 className="text-lg font-bold tracking-tight text-cedar-ink">
                {isZh ? "数据集版本管理" : "Dataset Version Management"}
              </h1>
            </div>
            <p className="text-xs text-cedar-muted">
              {dataset.name} · <RecordId value={dataset.id} displayId={dataset.display_id} locale={locale} />
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {onDeriveDraft && !dataset.has_draft && (
            <Button
              size="sm"
              variant="secondary"
              onPress={async () => {
                await onDeriveDraft(dataset.id);
                setSelectedVersionId(DRAFT_NODE_ID);
                setSearch("");
              }}
            >
              <GitBranch className="h-3.5 w-3.5" />
              {isZh ? "派生草稿版本" : "Derive Draft"}
            </Button>
          )}
          {dataset.has_draft && datasetVersions.length > 0 && (
            <Chip size="sm" variant="soft" color="warning">
              {isZh ? "草稿版本已派生" : "Draft Active"}
            </Chip>
          )}
          <Button size="sm" variant="secondary" onPress={() => void onPublishVersion(dataset.id, "train")}>
            <Plus className="h-3.5 w-3.5" />
            {isZh ? "发布新训练集版本" : "Publish Train Version"}
          </Button>
          <Button size="sm" variant="primary" onPress={() => void onPublishVersion(dataset.id, "test")}>
            <Plus className="h-3.5 w-3.5" />
            {isZh ? "发布新测试集版本" : "Publish Test Version"}
          </Button>
        </div>
      </div>

      {/* Top 4-column summary strip (matching Fig 3) */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
          <div className="text-[11px] font-medium text-cedar-subtle">Versioning</div>
          <div className="mt-1 text-sm font-semibold text-cedar-ink">{isZh ? "已启用 (Frozen)" : "Enabled"}</div>
        </div>
        <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
          <div className="text-[11px] font-medium text-cedar-subtle">Item kind</div>
          <div className="mt-1 font-mono text-sm font-semibold text-cedar-ink">dataset_items</div>
        </div>
        <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
          <div className="text-[11px] font-medium text-cedar-subtle">Head</div>
          <div className="mt-1 text-sm font-semibold text-cedar-ink">
            {headVersion ? headVersion.version_label.toUpperCase() : "—"}
          </div>
        </div>
        <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
          <div className="text-[11px] font-medium text-cedar-subtle">
            {isZh ? "当前工作区已回归样本" : "Working Members (Draft)"}
          </div>
          <div className="mt-1 text-sm font-semibold text-cedar-ink">
            {dataset.member_count} {isZh ? "条" : "items"}
          </div>
        </div>
      </div>

      {/* Main Split Layout: Left Git-style Timeline + Right Version Details & Data Items */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 items-start">
        {/* Left: Git-style Version History Timeline */}
        <aside className="lg:col-span-3 rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-cedar-ink">
                {isZh ? "版本时间线" : "Version history"}
              </h2>
              <p className="text-[11px] text-cedar-subtle">
                {isZh ? "Git 风格单父节点迭代链" : "Git-style single-parent history"}
              </p>
            </div>
            <Chip size="sm" variant="soft">
              {datasetVersions.length}
            </Chip>
          </div>

          {!hasDraft && datasetVersions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-cedar-border bg-cedar-bg p-4 text-center text-xs text-cedar-muted">
              {isZh
                ? "尚未发布冻结版本，请点击右上角发布首个版本。"
                : "No published versions yet. Publish a Train or Test version above."}
            </div>
          ) : (
            <div className="relative pl-4 space-y-2.5 before:absolute before:left-[7px] before:top-3 before:bottom-3 before:w-px before:bg-cedar-border">
              {hasDraft && (
                <button
                  type="button"
                  onClick={() => {
                    setSelectedVersionId(DRAFT_NODE_ID);
                    setSearch("");
                  }}
                  className={`relative block w-full rounded-xl border p-3 text-left transition-all ${
                    isDraftSelected
                      ? "border-amber-400 bg-amber-50/90 shadow-xs"
                      : "border-amber-200/80 bg-cedar-surface hover:border-amber-300 hover:bg-amber-50/40"
                  }`}
                >
                  <span
                    className={`absolute -left-[13px] top-4 h-2.5 w-2.5 rounded-full border-2 ${
                      isDraftSelected
                        ? "border-amber-500 bg-amber-500"
                        : "border-amber-400 bg-cedar-surface"
                    }`}
                  />
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-xs font-bold text-amber-900">DRAFT</span>
                    <Chip size="sm" variant="soft" color="warning">
                      {isZh ? "可编辑" : "EDITABLE"}
                    </Chip>
                  </div>
                  <div className="mt-1 text-[11px] text-cedar-muted">
                    {isZh ? `工作区草稿 · ${dataset.member_count} 条样本` : `WORKING DRAFT · ${dataset.member_count} members`}
                  </div>
                </button>
              )}
              {datasetVersions.map((ver, idx) => {
                const isSelected = !isDraftSelected && ver.id === selectedVersion?.id;
                const isHead = idx === 0;
                return (
                  <button
                    key={ver.id}
                    type="button"
                    onClick={() => {
                      setSelectedVersionId(ver.id);
                      setPage(1);
                      setDiffFilter("all");
                    }}
                    className={`relative block w-full rounded-xl border p-3 text-left transition-all ${
                      isSelected
                        ? "border-cedar-primary bg-cedar-primary-soft/75 shadow-xs"
                        : "border-cedar-separator bg-cedar-surface hover:border-cedar-field-border-hover hover:bg-cedar-bg"
                    }`}
                  >
                    <span
                      className={`absolute -left-[13px] top-4 h-2.5 w-2.5 rounded-full border-2 ${
                        isSelected
                          ? "border-cedar-primary bg-cedar-primary"
                          : "border-cedar-field-border-hover bg-cedar-surface"
                      }`}
                    />
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-xs font-bold text-cedar-ink">{ver.version_label.toUpperCase()}</span>
                      {isHead && (
                        <Chip size="sm" variant="soft" color="accent">
                          HEAD
                        </Chip>
                      )}
                      <Chip size="sm" variant="soft" color={ver.purpose === "test" ? "success" : "warning"}>
                        {ver.purpose.toUpperCase()}
                      </Chip>
                    </div>
                    <div className="mt-1 text-[11px] text-cedar-muted">
                      PUBLISHED · {ver.member_count} {isZh ? "条样本" : "members"}
                    </div>
                    <div className="mt-0.5 text-[10px] text-cedar-subtle">
                      {new Date(ver.created_at).toLocaleString()}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </aside>

        {/* Right: Draft Workspace OR Version Header + Data Items Diff List */}
        <section className="lg:col-span-9 space-y-4">
          {isDraftSelected ? (
            <>
              <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-base font-bold text-cedar-ink">
                      {isZh ? "工作区草稿 (Working Draft)" : "Working Draft"}
                    </span>
                    <Chip size="sm" variant="soft" color="warning">
                      DRAFT · EDITABLE
                    </Chip>
                    <span className="text-xs text-cedar-muted">
                      {draftItems.length || dataset.member_count} {isZh ? "条样本" : "members"}
                    </span>
                  </div>
                  <div className="text-xs text-amber-800">
                    {isZh
                      ? "支持在此直接修改草稿样本（已启用跨标签页互斥锁与服务端乐观锁保护）"
                      : "Edit draft items inline here (protected by cross-tab mutex & server CAS lock)"}
                  </div>
                </div>
              </div>

              <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="text-sm font-semibold text-cedar-ink">
                    {isZh ? "草稿样本列表（点击可在当前界面编辑）" : "Draft Data Items (Edit inline)"}
                  </div>
                  <div className="relative w-full sm:w-72">
                    <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
                    <Input
                      value={search}
                      onChange={e => setSearch(e.target.value)}
                      placeholder={isZh ? "搜索样本 Key..." : "Search sample key..."}
                      className="w-full pl-8"
                    />
                  </div>
                </div>

                {error && (
                  <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
                    {error}
                  </div>
                )}

                {draftLoading ? (
                  <div className="py-10 text-center text-xs text-cedar-muted">
                    {isZh ? "正在加载草稿样本…" : "Loading draft items…"}
                  </div>
                ) : filteredDraftItems.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-cedar-border bg-cedar-bg py-10 text-center text-xs text-cedar-muted">
                    {isZh ? "暂无匹配的草稿样本" : "No matching draft items"}
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {filteredDraftItems.map(item => (
                      <div
                        key={item.source_item_id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-surface px-4 py-3 transition-colors hover:border-amber-300 hover:bg-amber-50/20"
                      >
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-bold text-cedar-ink">
                              {item.stable_sample_key}
                            </span>
                            <Chip size="sm" variant="soft" color={item.draft_version > 0 ? "warning" : "default"}>
                              {item.draft_version > 0 ? `draft v${item.draft_version}` : isZh ? "未修改" : "Clean"}
                            </Chip>
                            <span className="text-[11px] text-cedar-subtle">
                              Item <RecordId value={item.source_item_id} displayId={item.display_id} locale={locale} />
                            </span>
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5">
                          <Button size="sm" variant="primary" onPress={() => setEditingDraftItem(item)}>
                            <Pencil className="h-3.5 w-3.5" />
                            {isZh ? "在当前页编辑" : "Edit Draft"}
                          </Button>
                          <a
                            href={`/datasets?datasetId=${encodeURIComponent(dataset.id)}&itemId=${encodeURIComponent(item.source_item_id)}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 rounded-lg border border-cedar-border bg-cedar-surface px-2.5 py-1.5 text-xs font-medium text-cedar-muted transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                            title={isZh ? "在新标签页打开" : "Open in new tab"}
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : selectedVersion && pageData ? (
            <>
              {/* Version Metadata Card */}
              <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-base font-bold text-cedar-ink">
                      {pageData.version_label.toUpperCase()}
                    </span>
                    <Chip size="sm" variant="soft">
                      PUBLISHED
                    </Chip>
                    {selectedVersion.id === headVersion?.id && (
                      <Chip size="sm" variant="soft" color="accent">
                        HEAD
                      </Chip>
                    )}
                    <span className="text-xs text-cedar-muted">
                      {pageData.counts.all} {isZh ? "条成员" : "members"}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {pageData.base_version_label && (
                      <Chip size="sm" variant="soft" color="accent">
                        <GitCommitHorizontal className="h-3 w-3 mr-1" />
                        Base {pageData.base_version_label.toUpperCase()}
                      </Chip>
                    )}
                    <span className="text-xs text-cedar-muted">
                      {isZh ? "发布于" : "Published"} {new Date(pageData.created_at).toLocaleString()}
                    </span>
                    <Button size="sm" variant="secondary" onPress={() => onExportVersion(selectedVersion)}>
                      <Download className="h-3.5 w-3.5" />
                      {isZh ? `导出 ${pageData.version_label.toUpperCase()}` : `Export ${pageData.version_label.toUpperCase()}`}
                    </Button>
                  </div>
                </div>

                {/* Copyable Manifest Digest Bar */}
                <div className="flex items-center justify-between gap-2 rounded-xl border border-cedar-separator bg-cedar-bg px-3 py-2">
                  <code className="font-mono text-xs text-cedar-ink truncate">{pageData.manifest_digest}</code>
                  <Button
                    isIconOnly
                    size="sm"
                    variant="ghost"
                    aria-label="Copy digest"
                    onPress={() => {
                      void navigator.clipboard.writeText(pageData.manifest_digest).then(() => {
                        setCopiedDigest(true);
                        setTimeout(() => setCopiedDigest(false), 1500);
                      });
                    }}
                  >
                    {copiedDigest ? (
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="h-3.5 w-3.5 text-cedar-muted" />
                    )}
                  </Button>
                </div>
              </div>

              {/* Data Items List & Diff Filters */}
              <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="text-sm font-semibold text-cedar-ink">
                    {isZh ? "版本数据成员（Data Items）" : "Data Items"}
                  </div>
                  {pageData.base_version_label && (
                    <span className="text-xs text-cedar-subtle">
                      {isZh
                        ? `对比基准版本：${pageData.base_version_label.toUpperCase()}`
                        : `Compared with Base ${pageData.base_version_label.toUpperCase()}`}
                    </span>
                  )}
                </div>

                {/* Search + Status Pills */}
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="relative w-full sm:w-80">
                    <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
                    <Input
                      value={search}
                      onChange={e => {
                        setSearch(e.target.value);
                        setPage(1);
                      }}
                      placeholder={
                        isZh
                          ? "搜索样本 Key、Item ID 或 Membership ID..."
                          : "Search Name, Item ID, Membership ID or Key..."
                      }
                      className="w-full pl-8"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {(
                      [
                        ["all", isZh ? "全部" : "All", pageData.counts.all],
                        ["unchanged", isZh ? "未变更" : "Unchanged", pageData.counts.unchanged],
                        ["modified", isZh ? "已修改" : "Modified", pageData.counts.modified],
                        ["added", isZh ? "新增" : "Added", pageData.counts.added],
                      ] as [DiffFilter, string, number][]
                    ).map(([key, label, count]) => {
                      const active = diffFilter === key;
                      return (
                        <button
                          key={key}
                          type="button"
                          onClick={() => {
                            setDiffFilter(key);
                            setPage(1);
                          }}
                          className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                            active
                              ? "border-cedar-ink bg-cedar-ink text-white"
                              : "border-cedar-border bg-cedar-surface text-cedar-muted hover:text-cedar-ink"
                          }`}
                        >
                          {label} ({count})
                        </button>
                      );
                    })}
                  </div>
                </div>

                {error && (
                  <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
                    {error}
                  </div>
                )}

                {loading ? (
                  <div className="py-10 text-center text-xs text-cedar-muted">
                    {isZh ? "正在加载版本成员…" : "Loading version members…"}
                  </div>
                ) : pageData.items.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-cedar-border bg-cedar-bg py-10 text-center text-xs text-cedar-muted">
                    {isZh ? "当前筛选条件下没有匹配的样本" : "No items match the current filter"}
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {pageData.items.map(item => (
                      <div
                        key={item.membership_id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-surface px-4 py-3 transition-colors hover:border-cedar-field-border-hover hover:bg-cedar-surface-subtle"
                      >
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-bold text-cedar-ink">
                              {item.stable_sample_key}
                            </span>
                            <Chip size="sm" variant="soft" color={diffChipColor(item.diff_status)}>
                              {item.diff_status.toUpperCase()}
                            </Chip>
                            <span className="text-[11px] text-cedar-subtle">
                              Membership <RecordId value={item.membership_id} displayId={item.membership_display_id} locale={locale} /> · Item <RecordId value={item.source_item_id} displayId={item.display_id} locale={locale} />
                            </span>
                          </div>
                          <div className="font-mono text-[11px] text-cedar-muted truncate">
                            Member Key: {item.stable_sample_key}
                          </div>
                          <div className="font-mono text-[11px] text-cedar-subtle truncate">
                            Content Hash: {item.sample_digest}
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5">
                          <a
                            href={`/datasets?datasetId=${encodeURIComponent(dataset.id)}&versionId=${encodeURIComponent(selectedVersion.id)}&itemId=${encodeURIComponent(item.source_item_id)}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-cedar-border bg-cedar-surface px-3 py-1.5 text-xs font-semibold text-cedar-ink transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                          >
                            <Eye className="h-3.5 w-3.5" />
                            {isZh ? "只读画布" : "View Canvas"}
                            <ExternalLink className="h-3 w-3 opacity-80" />
                          </a>
                          <Button size="sm" variant="secondary" onPress={() => setDetailItem(item)}>
                            {isZh ? "查看血缘与对比" : "View details"}
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Pagination Bar */}
                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-cedar-separator pt-3 text-xs text-cedar-muted">
                  <span>
                    {isZh ? `共 ${pageData.total} 条` : `Total ${pageData.total} items`}
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      isDisabled={page <= 1}
                      onPress={() => setPage(p => Math.max(1, p - 1))}
                    >
                      {isZh ? "上一页" : "Prev"}
                    </Button>
                    <span className="px-2 font-medium text-cedar-ink">
                      {page} / {totalPages}
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      isDisabled={page >= totalPages}
                      onPress={() => setPage(p => Math.min(totalPages, p + 1))}
                    >
                      {isZh ? "下一页" : "Next"}
                    </Button>
                    <CedarSelect
                      size="sm"
                      value={String(pageSize)}
                      onChange={v => {
                        setPageSize(Number(v));
                        setPage(1);
                      }}
                      options={[
                        { value: "10", label: "10 / page" },
                        { value: "20", label: "20 / page" },
                        { value: "50", label: "50 / page" },
                      ]}
                    />
                  </div>
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-2xl border border-dashed border-cedar-border bg-cedar-surface p-12 text-center text-sm text-cedar-muted">
              {isZh
                ? "该数据集还没有已发布的冻结版本，点击右上角即可发布首个版本并开启时间线追踪。"
                : "No published versions for this dataset yet. Publish one to inspect version history and item lineage."}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
