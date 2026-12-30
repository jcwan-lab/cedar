import type { ApiResult } from "../../core/api/client";
import {
  fetchDatasetVersions,
  fetchDatasets,
  fetchExportRecord,
  fetchExportRecords,
} from "../../core/api/datasets";
import {
  fetchProjectBatches,
  fetchProjectExportTaskDetailApi,
  fetchProjectExportTasksApi,
  fetchWorkspaceProjects,
} from "../../core/api/workflow";
import type { DatasetVersionListItem, ExportRecordSummary, ProjectExportTask } from "../../core/types/datasets";
import type { Message } from "../../core/types/navigator";
import type { BatchSummary } from "../../core/types/workflow";

export type Kind = NonNullable<Message["evidence"]["export_panel"]>;
export type RecordRow = ProjectExportTask | ExportRecordSummary;
export type Target = { id: string; display_id: number; name: string };
export type Options = { targets: Target[]; versions: DatasetVersionListItem[] };
export type History = { batches: BatchSummary[]; records: RecordRow[] };

export function unwrap<T>(response: ApiResult<T>): T {
  if (!response.ok) throw new Error("Export request failed");
  return response.data;
}

export async function options(workspace: string, kind: Kind, folder?: string): Promise<Options> {
  if (kind === "project") return { targets: unwrap(await fetchWorkspaceProjects(workspace)), versions: [] };
  const versions = unwrap(await fetchDatasetVersions(workspace));
  const targets: Target[] = [];
  let offset = 0;
  do {
    const page = unwrap(await fetchDatasets(workspace, folder, 200, offset));
    targets.push(...page.items);
    offset += page.items.length;
    if (!page.items.length || offset >= page.total) break;
  } while (true);
  return { targets, versions };
}

export async function history(workspace: string, kind: Kind, target: string): Promise<History> {
  if (kind === "dataset") return { batches: [], records: unwrap(await fetchExportRecords(workspace)) };
  const [batches, tasks] = await Promise.all([
    fetchProjectBatches(workspace, target),
    fetchProjectExportTasksApi(workspace, target),
  ]);
  return { batches: unwrap(batches), records: unwrap(tasks).filter((row) => row.mode === "download") };
}

export async function detail(workspace: string, kind: Kind, target: string, id: string): Promise<RecordRow> {
  if (kind === "dataset") return unwrap(await fetchExportRecord(workspace, id));
  return unwrap(await fetchProjectExportTaskDetailApi(workspace, target, id));
}
