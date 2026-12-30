import { useEffect, useState } from "react";
import { Button, Chip } from "@heroui/react";
import { Clock, Download, Loader2, User } from "lucide-react";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import { fetchExportRecords } from "../../core/api/datasets";
import { withAttachmentDownload } from "../../core/api/jobs";
import type { Locale } from "../../core/enums";
import type { ExportRecordSummary } from "../../core/types/datasets";
import { useAsyncJobs } from "../jobs/AsyncJobsContext";

interface ExportsViewProps {
  workspaceId: string;
  locale: Locale;
  canReadDatasets: boolean;
}

export function ExportsView({ workspaceId, locale, canReadDatasets }: ExportsViewProps) {
  const isZh = locale === "zh-CN";
  const { jobsById, openTimeline } = useAsyncJobs();
  const [exports, setExports] = useState<ExportRecordSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void fetchExportRecords(workspaceId).then(res => {
      if (res.ok) setExports(res.data);
      else setError(res.error?.message ?? "Failed to load export records");
    });
  }, [workspaceId]);

  const columns: TableColumnDef<ExportRecordSummary>[] = [
    {
      key: "recipe",
      header: isZh ? "导出方案名称" : "Recipe",
      render: r => (
        <div>
          <div className="font-semibold text-cedar-ink">{r.recipe_name}</div>
          <div className="font-mono text-[11px] text-cedar-muted">{r.manifest_digest.slice(0, 14)}…</div>
        </div>
      ),
    },
    {
      key: "format",
      header: isZh ? "格式与附件" : "Format & Archive",
      render: r => (
        <div className="flex flex-wrap items-center gap-1.5">
          <Chip size="sm" variant="soft" color="accent">
            {r.export_format} · ZIP
          </Chip>
          <Chip size="sm" variant="soft">
            {r.include_attachments
              ? isZh
                ? `含附件 (${r.attachment_count})`
                : `Attachments (${r.attachment_count})`
              : isZh
                ? "不含附件"
                : "No attachments"}
          </Chip>
        </div>
      ),
    },
    {
      key: "creator",
      header: isZh ? "创建者" : "Creator",
      render: r => (
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-cedar-ink">
          <User className="h-3.5 w-3.5 text-cedar-subtle" />
          {r.requested_by_username ?? "—"}
        </span>
      ),
    },
    {
      key: "created_at",
      header: isZh ? "创建时间" : "Created At",
      render: r => (
        <span className="text-xs text-cedar-muted whitespace-nowrap">
          {new Date(r.created_at).toLocaleString()}
        </span>
      ),
    },
    {
      key: "status",
      header: isZh ? "状态与进度" : "Status & Progress",
      render: r => {
        const liveJob = r.job_id ? jobsById.get(r.job_id) : undefined;
        const pct = liveJob ? liveJob.progress_percent : r.progress_percent;
        return (
          <div className="flex items-center gap-1.5">
            <Chip
              size="sm"
              variant="soft"
              color={
                r.status === "ready"
                  ? "success"
                  : r.status === "failed"
                    ? "danger"
                    : r.status === "running"
                      ? "accent"
                      : "warning"
              }
            >
              {r.status}
            </Chip>
            <span className="font-mono text-[11px] text-cedar-muted">{pct}%</span>
          </div>
        );
      },
    },
    {
      key: "actions",
      header: isZh ? "操作 / 下载" : "Actions",
      align: "right",
      render: r => (
        <div className="flex items-center justify-end gap-1.5">
          {r.job_id && (
            <Button size="sm" variant="ghost" onPress={() => openTimeline(r.job_id)}>
              <Clock className="h-3.5 w-3.5" />
              {isZh ? "时间线" : "Timeline"}
            </Button>
          )}
          {r.download_url ? (
            <a href={withAttachmentDownload(r.download_url)} download>
              <Button size="sm" variant="primary">
                <Download className="h-3.5 w-3.5" />
                {isZh ? "下载" : "Download"}
              </Button>
            </a>
          ) : (
            <Button size="sm" variant="secondary" isDisabled>
              {(r.status === "pending" || r.status === "running") && (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              )}
              {r.status === "failed"
                ? isZh
                  ? "失败"
                  : "Failed"
                : isZh
                  ? "生成中"
                  : "Building"}
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
          {isZh ? "训练导出记录 (Exports)" : "Training Exports"}
        </h1>
        <p className="mt-1 text-sm text-cedar-muted">
          {isZh
            ? "所有导出均以异步任务执行并绑定冻结版本清单摘要，下载前实时校验源数据集目录权限。"
            : "Every export runs asynchronously, records its frozen manifest digest, and re-verifies source folder access on download."}
        </p>
      </div>
      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      <PaginatedTable
        navigatorView={canReadDatasets ? "exports" : undefined}
        rows={exports}
        rowKey={r => r.id}
        columns={columns}
        locale={locale}
        searchPlaceholder={isZh ? "搜索导出方案或创建者..." : "Search export recipes or creators..."}
        searchFilter={(r, q) =>
          r.recipe_name.toLowerCase().includes(q) ||
          (r.requested_by_username ?? "").toLowerCase().includes(q)
        }
        emptyTitle={isZh ? "暂无导出记录" : "No exports yet"}
        emptyDescription={isZh ? "前往「数据集 → 冻结版本」发起异步训练导出。" : "Go to Datasets → Frozen Versions to create an async export."}
      />
    </div>
  );
}
