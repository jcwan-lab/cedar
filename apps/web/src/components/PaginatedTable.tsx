import { matchesDisplayId, RecordId } from "./RecordId";
import { CedarSelect } from "./CedarSelect";
import { usePageLayer } from "../features/navigator/PageState";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Button, Chip, Input, Pagination } from "@heroui/react";
import { ChevronLeft, ChevronRight, Inbox, Search } from "lucide-react";
import type { Locale } from "../core/enums";

export interface TableColumnDef<T> {
  key: string;
  header: string;
  width?: string;
  align?: "left" | "center" | "right";
  render: (row: T) => ReactNode;
}

interface PaginatedTableProps<T> {
  navigatorView?: "runners" | "models" | "projects" | "templates" | "runs" | "outputs" | "matrix" | "groups" | "exports";
  navigatorFolder?: string;
  navigatorAttempt?: (row: T) => string | null;
  rows: T[];
  rowKey: (row: T) => string;
  columns: TableColumnDef<T>[];
  locale: Locale;
  /** Optional server-side pagination control. Omit for built-in client pagination. */
  serverTotal?: number;
  page?: number;
  pageSize?: number;
  onPageChange?: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
  /** Built-in search filter for client-side tables */
  searchPlaceholder?: string;
  searchFilter?: (row: T, query: string) => boolean;
  toolbarExtra?: ReactNode;
  emptyTitle?: string;
  emptyDescription?: string;
  isLoading?: boolean;
}

const PAGE_SIZES = [10, 20, 50];

export function PaginatedTable<T extends { display_id: number }>({
  navigatorView,
  navigatorFolder,
  navigatorAttempt,
  rows,
  rowKey,
  columns: dataColumns,
  locale,
  serverTotal,
  page: controlledPage,
  pageSize: controlledPageSize,
  onPageChange,
  onPageSizeChange,
  searchPlaceholder,
  searchFilter,
  toolbarExtra,
  emptyTitle,
  emptyDescription,
  isLoading = false,
}: PaginatedTableProps<T>) {
  const columns: TableColumnDef<T>[] = [
    { key: "id", header: "ID", width: "1%", render: row => <RecordId displayId={row.display_id} value={rowKey(row)} locale={locale} /> },
    ...dataColumns,
  ];
  const [innerPage, setInnerPage] = useState(1);
  const [innerPageSize, setInnerPageSize] = useState(10);
  const [query, setQuery] = useState("");

  const isZh = locale === "zh-CN";
  const page = controlledPage ?? innerPage;
  const pageSize = controlledPageSize ?? innerPageSize;

  const filtered = useMemo(() => {
    if (!searchFilter || !query.trim()) return rows;
    const q = query.trim().toLowerCase();
    return rows.filter(r => matchesDisplayId(r.display_id, q) || searchFilter(r, q));
  }, [rows, query, searchFilter]);

  const totalCount = serverTotal ?? filtered.length;
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
  const safePage = Math.min(page, totalPages);

  const visibleRows = useMemo(() => {
    if (serverTotal !== undefined) return rows;
    const start = (safePage - 1) * pageSize;
    return filtered.slice(start, start + pageSize);
  }, [filtered, rows, serverTotal, safePage, pageSize]);

  const list = navigatorView ? {
    bound: true, query: query.trim().slice(0, 256), number: safePage,
    size: pageSize, rows: visibleRows.map(rowKey),
  } : null;
  usePageLayer(navigatorView && list ? navigatorView === "outputs"
    ? { view: "outputs", samples: list }
    : navigatorView === "exports" ? {view: navigatorView, folder_id:navigatorFolder, window:list}
    : { view: navigatorView, window: list, attempts: navigatorAttempt && visibleRows.map(navigatorAttempt) }
    : null, undefined, 2);

  const registryId=navigatorView === "runners" || navigatorView === "models" ? new URLSearchParams(window.location.search).get("registryId") : null;
  const targetIndex=registryId?rows.findIndex(row=>rowKey(row)===registryId):-1;
  useEffect(()=>{
    if (targetIndex>=0) setInnerPage(Math.floor(targetIndex/pageSize)+1);
  },[targetIndex,registryId]);
  function handlePage(next: number) {
    const clamped = Math.max(1, Math.min(totalPages, next));
    if (onPageChange) onPageChange(clamped);
    else setInnerPage(clamped);
  }

  function handlePageSize(nextSize: number) {
    if (onPageSizeChange) onPageSizeChange(nextSize);
    else setInnerPageSize(nextSize);
    if (onPageChange) onPageChange(1);
    else setInnerPage(1);
  }

  const pageNumbers = useMemo(() => {
    const nums: number[] = [];
    const start = Math.max(1, safePage - 2);
    const end = Math.min(totalPages, start + 4);
    for (let i = start; i <= end; i += 1) nums.push(i);
    return nums;
  }, [safePage, totalPages]);

  const rangeStart = totalCount === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const rangeEnd = Math.min(totalCount, safePage * pageSize);

  return (
    <div className="rounded-2xl border border-cedar-border bg-white shadow-[0_1px_3px_rgba(30,27,46,0.04)] overflow-hidden">
      {(searchFilter || toolbarExtra) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-cedar-separator px-5 py-3.5 bg-cedar-surface-subtle">
          <div className="flex items-center gap-3 flex-1 min-w-[220px]">
            {searchFilter && (
              <div className="relative w-full max-w-xs">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-cedar-subtle" />
                <Input
                  value={query}
                  onChange={e => {
                    setQuery(e.target.value);
                    handlePage(1);
                  }}
                  placeholder={searchPlaceholder ?? (isZh ? "搜索..." : "Search...")}
                  className="w-full pl-9 h-9 text-sm bg-white border border-cedar-field-border rounded-xl"
                />
              </div>
            )}
            <Chip size="sm" variant="soft" color="accent">
              {isZh ? `共 ${totalCount} 条` : `${totalCount} total`}
            </Chip>
          </div>
          {toolbarExtra && <div className="flex items-center gap-2 flex-wrap">{toolbarExtra}</div>}
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-cedar-separator bg-[#f8f7fc]">
              {columns.map(col => (
                <th
                  key={col.key}
                  style={col.width ? { width: col.width } : undefined}
                  className={`px-5 py-3 text-xs font-semibold uppercase tracking-wider text-cedar-muted ${
                    col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left"
                  }`}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[#f0eef7] text-sm">
            {isLoading ? (
              <tr>
                <td colSpan={columns.length} className="px-5 py-12 text-center text-cedar-muted">
                  {isZh ? "加载数据中..." : "Loading records..."}
                </td>
              </tr>
            ) : visibleRows.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-5 py-14 text-center">
                  <div className="mx-auto flex max-w-sm flex-col items-center gap-2 text-cedar-muted">
                    <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-cedar-surface-muted text-cedar-primary">
                      <Inbox className="h-5 w-5" />
                    </div>
                    <div className="text-sm font-semibold text-cedar-ink">
                      {emptyTitle ?? (isZh ? "暂无数据" : "No records found")}
                    </div>
                    {emptyDescription && <p className="text-xs text-cedar-muted">{emptyDescription}</p>}
                  </div>
                </td>
              </tr>
            ) : (
              visibleRows.map(row => (
                <tr key={rowKey(row)} id={navigatorView ? "nav-target-"+rowKey(row):undefined}
                  className={registryId===rowKey(row)?"bg-cedar-primary-soft":"transition-colors hover:bg-[#faf9fe]"}>
                  {columns.map(col => (
                    <td
                      key={col.key}
                      className={`px-5 py-3.5 align-middle text-cedar-ink ${
                        col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left"
                      }`}
                    >
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-cedar-separator bg-cedar-surface-subtle px-5 py-3">
        <div className="flex items-center gap-3 text-xs text-cedar-muted">
          <span>
            {isZh
              ? `显示第 ${rangeStart} – ${rangeEnd} 条，共 ${totalCount} 条`
              : `Showing ${rangeStart}–${rangeEnd} of ${totalCount}`}
          </span>
          <label className="flex items-center gap-1.5">
            <span>{isZh ? "每页" : "Rows"}</span>
            <CedarSelect
              ariaLabel={isZh ? "每页" : "Rows"}
              size="sm"
              className="!py-1 !rounded-lg"
              value={String(pageSize)}
              onChange={value => handlePageSize(Number(value))}
              options={PAGE_SIZES.map(size => ({ value: String(size), label: String(size) }))}
            />
          </label>
        </div>

        <Pagination size="sm">
          <Pagination.Content className="flex items-center gap-1">
            <Pagination.Item>
              <Button
                size="sm"
                variant="ghost"
                isDisabled={safePage <= 1}
                onPress={() => handlePage(safePage - 1)}
                className="h-8 min-w-8 px-2"
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
            </Pagination.Item>
            {pageNumbers.map(num => (
              <Pagination.Item key={num}>
                <Button
                  size="sm"
                  variant={num === safePage ? "primary" : "ghost"}
                  onPress={() => handlePage(num)}
                  className="h-8 min-w-8 px-2.5 text-xs"
                >
                  {num}
                </Button>
              </Pagination.Item>
            ))}
            <Pagination.Item>
              <Button
                size="sm"
                variant="ghost"
                isDisabled={safePage >= totalPages}
                onPress={() => handlePage(safePage + 1)}
                className="h-8 min-w-8 px-2"
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </Pagination.Item>
          </Pagination.Content>
        </Pagination>
      </div>
    </div>
  );
}
