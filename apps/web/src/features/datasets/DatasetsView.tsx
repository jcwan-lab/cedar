import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Button, Chip, Input, Switch, Tabs } from "@heroui/react";
import {
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Database,
  Download,
  ExternalLink,
  Eye,
  Folder,
  FolderInput,
  FolderPlus,
  GitBranch,
  Globe,
  Loader2,
  Lock,
  MoreHorizontal,
  PackagePlus,
  Paperclip,
  Pencil,
  Plus,
  Search,
  Settings2,
  Trash2,
  User,
  UserMinus,
  UserPlus,
  Users,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable } from "../../components/PaginatedTable";
import { listWorkspaceMembers, type WorkspaceMemberRecord } from "../../core/api/acl";
import {
  createDatasetApi,
  createDatasetFolder,
  createExportApi,
  fetchDatasetFolders,
  fetchDatasetItems,
  fetchDatasets,
  fetchDatasetVersions,
  fetchExportRecords,
  grantFolderMemberApi,
  moveDatasetApi,
  moveDatasetFolderApi,
  publishDatasetVersionApi,
  revokeFolderMemberApi,
  updateDatasetFolderApi,
} from "../../core/api/datasets";
import { withAttachmentDownload } from "../../core/api/jobs";
import { fetchWorkspaceTemplates } from "../../core/api/templates";
import type { DatasetPurpose, ExportFormat, Locale } from "../../core/enums";
import type {
  DatasetFolder,
  DatasetItemDetail,
  DatasetSummary,
  DatasetVersionListItem,
  ExportRecordSummary,
} from "../../core/types/datasets";
import type { TemplateItem } from "../../core/types/templates";
import { useAsyncJobs } from "../jobs/AsyncJobsContext";
import {
  MoveDatasetModal,
  MoveFolderModal,
  PublishDatasetVersionModal,
} from "./DatasetActionModals";
import { DatasetItemCanvasView } from "./DatasetItemCanvasView";
import { DatasetVersionManagementView } from "./DatasetVersionManagementView";

interface DatasetsViewProps {
  workspaceId: string;
  isAdmin?: boolean;
  canExport?: boolean;
  locale: Locale;
}

interface ReverseMappingRow {
  targetCol: string;
  sourcePath: string;
  op: "direct" | "join" | "scale" | "enum_map";
  param: string;
}

function parseEnumMapParam(raw: string): Record<string, string> {
  const trimmed = raw.trim();
  if (!trimmed) return {};
  if (trimmed.startsWith("{")) {
    try {
      const parsed = JSON.parse(trimmed) as Record<string, unknown>;
      const out: Record<string, string> = {};
      for (const [k, v] of Object.entries(parsed)) out[k] = String(v);
      return out;
    } catch {
      return {};
    }
  }
  const out: Record<string, string> = {};
  for (const part of trimmed.split(",")) {
    const eqIdx = part.indexOf("=");
    if (eqIdx === -1) continue;
    const k = part.slice(0, eqIdx).trim();
    const v = part.slice(eqIdx + 1).trim();
    if (k) out[k] = v;
  }
  return out;
}

export function DatasetsView({
  workspaceId,
  isAdmin = false,
  canExport = true,
  locale,
}: DatasetsViewProps) {
  const isZh = locale === "zh-CN";
  const { jobs, jobsById, openTimeline, refreshJobs, trackJob } = useAsyncJobs();
  const [folders, setFolders] = useState<DatasetFolder[]>([]);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [versions, setVersions] = useState<DatasetVersionListItem[]>([]);
  const [exportsList, setExportsList] = useState<ExportRecordSummary[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [wsMembers, setWsMembers] = useState<WorkspaceMemberRecord[]>([]);
  const [folderSearch, setFolderSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [latestExport, setLatestExport] = useState<ExportRecordSummary | null>(null);

  // Create Folder modal (with name, parent, description, bound template)
  const [folderModal, setFolderModal] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [newFolderDesc, setNewFolderDesc] = useState("");
  const [newFolderParent, setNewFolderParent] = useState("");
  const [newFolderTemplate, setNewFolderTemplate] = useState("");

  // Edit Folder Config modal (Admin only)
  const [editFolder, setEditFolder] = useState<DatasetFolder | null>(null);
  const [editFolderName, setEditFolderName] = useState("");
  const [editFolderDesc, setEditFolderDesc] = useState("");
  const [editFolderTemplate, setEditFolderTemplate] = useState("");

  // Folder Members ACL modal (Admin only — folder members can read/write all datasets inside)
  const [membersFolderId, setMembersFolderId] = useState<string | null>(null);
  const [pickMemberUserId, setPickMemberUserId] = useState("");

  // Create Dataset modal (with language description + folder template inheritance)
  const [dsModal, setDsModal] = useState(false);
  const [newDsName, setNewDsName] = useState("");
  const [newDsDesc, setNewDsDesc] = useState("");
  const [newDsLanguage, setNewDsLanguage] = useState("zh-CN / Mandarin");
  const [newDsFolder, setNewDsFolder] = useState("");
  const [newDsTemplate, setNewDsTemplate] = useState("");

  // Export & Lineage & Full-Page Version Management
  const [exportVersion, setExportVersion] = useState<DatasetVersionListItem | null>(null);
  const [managedDataset, setManagedDataset] = useState<DatasetSummary | null>(null);
  const [selectedFolderId, setSelectedFolderId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("folderId"),
  );
  const [deepLinkVersionId, setDeepLinkVersionId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("versionId"),
  );
  const [deepLinkHandled, setDeepLinkHandled] = useState(false);
  const [recipeName, setRecipeName] = useState("Training Export v1");
  const [exportFmt, setExportFmt] = useState<ExportFormat>("jsonl");
  const [includeAttachments, setIncludeAttachments] = useState(true);
  const [mappingRows, setMappingRows] = useState<ReverseMappingRow[]>([]);

  // Publish version modal (with split_batch_id & parent_version_id) + Move folder / Move dataset modals
  const [publishDialog, setPublishDialog] = useState<{ dataset: DatasetSummary; purpose: DatasetPurpose } | null>(null);
  const [movingFolder, setMovingFolder] = useState<DatasetFolder | null>(null);
  const [movingDataset, setMovingDataset] = useState<DatasetSummary | null>(null);
  const [modalBusy, setModalBusy] = useState(false);

  // Expandable item-level sub-list per dataset + per-dataset Version Switcher (Draft vs Frozen Versions) + Full-Page Canvas view
  const [expandedDatasets, setExpandedDatasets] = useState<Record<string, boolean>>({});
  const [selectedVersionByDataset, setSelectedVersionByDataset] = useState<Record<string, string | null>>({});
  const [itemsByKey, setItemsByKey] = useState<Record<string, DatasetItemDetail[]>>({});
  const [loadingItemsFor, setLoadingItemsFor] = useState<Record<string, boolean>>({});
  const [openVersionMenuFor, setOpenVersionMenuFor] = useState<string | null>(null);
  const [openMoreMenuFor, setOpenMoreMenuFor] = useState<string | null>(null);
  const [activeCanvasItem, setActiveCanvasItem] = useState<{
    dataset: DatasetSummary;
    item: DatasetItemDetail;
  } | null>(null);

  useEffect(() => {
    if (!openVersionMenuFor && !openMoreMenuFor) return;
    function handleDocClick() {
      setOpenVersionMenuFor(null);
      setOpenMoreMenuFor(null);
    }
    document.addEventListener("click", handleDocClick);
    return () => document.removeEventListener("click", handleDocClick);
  }, [openVersionMenuFor, openMoreMenuFor]);

  async function loadDatasetItemsForVersion(datasetId: string, versionId: string | null, force = false) {
    const cacheKey = `${datasetId}:${versionId ?? "draft"}`;
    if (!force && itemsByKey[cacheKey]) return;
    setLoadingItemsFor(prev => ({ ...prev, [datasetId]: true }));
    const res = await fetchDatasetItems(workspaceId, datasetId, versionId);
    setLoadingItemsFor(prev => ({ ...prev, [datasetId]: false }));
    if (res.ok) {
      setItemsByKey(prev => ({ ...prev, [cacheKey]: res.data }));
    } else {
      setError(res.error?.message ?? "Failed to load dataset items");
    }
  }

  async function toggleExpandDatasetItems(ds: DatasetSummary) {
    const next = !expandedDatasets[ds.id];
    setExpandedDatasets(prev => ({ ...prev, [ds.id]: next }));
    if (next) {
      const activeVerId = selectedVersionByDataset[ds.id] ?? null;
      await loadDatasetItemsForVersion(ds.id, activeVerId);
    }
  }

  async function handleSelectDatasetVersion(ds: DatasetSummary, versionId: string | null) {
    setSelectedVersionByDataset(prev => ({ ...prev, [ds.id]: versionId }));
    setOpenVersionMenuFor(null);
    setExpandedDatasets(prev => ({ ...prev, [ds.id]: true }));
    await loadDatasetItemsForVersion(ds.id, versionId);
  }

  async function loadAll() {
    setError(null);
    const [fRes, dRes, vRes, eRes, tRes, mRes] = await Promise.all([
      fetchDatasetFolders(workspaceId),
      fetchDatasets(workspaceId, undefined, 200, 0),
      fetchDatasetVersions(workspaceId),
      canExport ? fetchExportRecords(workspaceId) : Promise.resolve({ ok: true as const, status: 200, data: [] as ExportRecordSummary[] }),
      fetchWorkspaceTemplates(workspaceId),
      isAdmin ? listWorkspaceMembers(workspaceId) : Promise.resolve({ ok: false as const, status: 403, error: null }),
    ]);
    if (fRes.ok) {
      setFolders(fRes.data);
      if (fRes.data[0] && !newDsFolder) setNewDsFolder(fRes.data[0].id);
    }
    if (dRes.ok) {
      setDatasets(dRes.data.items);
      if (!deepLinkHandled) {
        const params = new URLSearchParams(window.location.search);
        const urlDsId = params.get("datasetId");
        const urlItemId = params.get("itemId");
        const urlVerId = params.get("versionId");
        if (urlDsId && urlItemId) {
          const match = dRes.data.items.find(d => d.id === urlDsId);
          if (match) {
            setSelectedFolderId(match.folder_id);
            const itemsRes = await fetchDatasetItems(workspaceId, match.id, urlVerId);
            if (itemsRes.ok) {
              const cacheKey = `${match.id}:${urlVerId ?? "draft"}`;
              setItemsByKey(prev => ({ ...prev, [cacheKey]: itemsRes.data }));
              const foundItem = itemsRes.data.find(i => i.source_item_id === urlItemId);
              if (foundItem) {
                setActiveCanvasItem({ dataset: match, item: foundItem });
              }
            }
          }
          setDeepLinkHandled(true);
        } else if (urlDsId) {
          const match = dRes.data.items.find(d => d.id === urlDsId);
          if (match) {
            setSelectedFolderId(match.folder_id);
            setManagedDataset(match);
          }
          setDeepLinkHandled(true);
        } else if (urlVerId && vRes.ok) {
          const ver = vRes.data.find(v => v.id === urlVerId);
          if (ver) {
            const match = dRes.data.items.find(d => d.id === ver.dataset_id);
            if (match) {
              setSelectedFolderId(match.folder_id);
              setManagedDataset(match);
            }
          }
          setDeepLinkHandled(true);
        }
      }
    } else setError(dRes.error?.message ?? "Failed to load datasets");
    if (vRes.ok) setVersions(vRes.data);
    if (eRes.ok) setExportsList(eRes.data);
    if (tRes.ok) {
      setTemplates(tRes.data);
      if (tRes.data[0] && !newDsTemplate) setNewDsTemplate(tRes.data[0].id);
      if (tRes.data[0] && !newFolderTemplate) setNewFolderTemplate(tRes.data[0].id);
    }
    if (mRes.ok) setWsMembers(mRes.data);
  }

  useEffect(() => {
    void loadAll();
  }, [workspaceId, isAdmin]);

  const datasetExportJobsFp = useMemo(() => {
    return jobs
      .filter(j => j.subject_type === "export_record")
      .map(j => `${j.id}:${j.status}:${j.progress_percent}`)
      .join("|");
  }, [jobs]);

  const prevDatasetJobsFpRef = useRef(datasetExportJobsFp);
  useEffect(() => {
    if (!canExport) return;
    if (prevDatasetJobsFpRef.current !== datasetExportJobsFp) {
      prevDatasetJobsFpRef.current = datasetExportJobsFp;
      void fetchExportRecords(workspaceId).then(res => {
        if (res.ok) setExportsList(res.data);
      });
    }
  }, [datasetExportJobsFp, workspaceId, canExport]);

  const templateNameById = useMemo(() => new Map(templates.map(t => [t.id, t.name])), [templates]);
  const folderById = useMemo(() => new Map(folders.map(f => [f.id, f])), [folders]);
  const memberById = useMemo(() => new Map(wsMembers.map(m => [m.user_id, m.username])), [wsMembers]);

  function getFolderPath(folderId: string): string {
    const parts: string[] = [];
    let cur: string | null = folderId;
    const seen = new Set<string>();
    while (cur && !seen.has(cur)) {
      seen.add(cur);
      const f = folderById.get(cur);
      if (!f) break;
      parts.unshift(f.name);
      cur = f.parent_id;
    }
    return parts.join(" / ");
  }

  function openCreateDatasetForFolder(folder: DatasetFolder | null) {
    const targetFolderId = folder?.id ?? folders[0]?.id ?? "";
    setNewDsFolder(targetFolderId);
    setNewDsTemplate(folder?.template_id ?? templates[0]?.id ?? "");
    setNewDsName("");
    setNewDsDesc("");
    setNewDsLanguage("zh-CN / Mandarin");
    setDsModal(true);
  }

  function openEditFolderModal(folder: DatasetFolder) {
    setEditFolder(folder);
    setEditFolderName(folder.name);
    setEditFolderDesc(folder.description ?? "");
    setEditFolderTemplate(folder.template_id ?? "");
  }

  async function handleCreateFolder() {
    if (!newFolderName.trim()) return;
    setError(null);
    const res = await createDatasetFolder(workspaceId, {
      name: newFolderName.trim(),
      parent_id: newFolderParent || null,
      description: newFolderDesc.trim(),
      template_id: newFolderTemplate || null,
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create folder");
      return;
    }
    setFolderModal(false);
    setNewFolderName("");
    setNewFolderDesc("");
    setNewFolderParent("");
    setNewFolderTemplate("");
    await loadAll();
  }

  async function handleSaveFolderConfig() {
    if (!editFolder || !editFolderName.trim()) return;
    setError(null);
    const res = await updateDatasetFolderApi(workspaceId, editFolder.id, {
      name: editFolderName.trim(),
      description: editFolderDesc.trim(),
      template_id: editFolderTemplate || null,
      clear_template: editFolderTemplate === "",
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to update folder configuration");
      return;
    }
    setEditFolder(null);
    setNotice(isZh ? `目录「${res.data.name}」配置已更新` : `Updated folder "${res.data.name}" settings`);
    await loadAll();
  }

  async function handleGrantFolderMember() {
    if (!membersFolderId || !pickMemberUserId) return;
    setError(null);
    const res = await grantFolderMemberApi(workspaceId, membersFolderId, pickMemberUserId);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to grant folder member");
      return;
    }
    setPickMemberUserId("");
    await loadAll();
  }

  async function handleRevokeFolderMember(folderId: string, userId: string) {
    setError(null);
    const res = await revokeFolderMemberApi(workspaceId, folderId, userId);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to revoke folder member");
      return;
    }
    await loadAll();
  }

  async function handleCreateDataset() {
    const selectedFolderObj = folderById.get(newDsFolder);
    const effectiveTemplate = newDsTemplate || selectedFolderObj?.template_id || "";
    if (!newDsName.trim() || !newDsFolder || !effectiveTemplate || !newDsLanguage.trim()) return;
    setError(null);
    const res = await createDatasetApi(workspaceId, {
      folder_id: newDsFolder,
      template_id: effectiveTemplate,
      name: newDsName.trim(),
      description: newDsDesc.trim(),
      language: newDsLanguage.trim(),
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create dataset");
      return;
    }
    setDsModal(false);
    setNewDsName("");
    setNewDsDesc("");
    await loadAll();
  }

  async function openPublishModalForDataset(datasetId: string, purpose: DatasetPurpose) {
    const ds = datasets.find(d => d.id === datasetId) ?? managedDataset;
    if (!ds) return;
    setError(null);
    setNotice(null);
    setPublishDialog({ dataset: ds, purpose });
  }

  async function handleConfirmPublishVersion(payload: {
    datasetId: string;
    purpose: DatasetPurpose;
    splitBatchId: string | null;
    parentVersionId: string | null;
  }) {
    setModalBusy(true);
    setError(null);
    setNotice(null);
    const res = await publishDatasetVersionApi(workspaceId, payload.datasetId, payload.purpose, {
      splitBatchId: payload.splitBatchId,
      parentVersionId: payload.parentVersionId,
    });
    setModalBusy(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to publish version");
      return;
    }
    setPublishDialog(null);
    setNotice(
      isZh
        ? `已发布冻结版本 v${res.data.version_number} (${payload.purpose.toUpperCase()})${payload.splitBatchId ? ` · split_batch=${payload.splitBatchId}` : ""}`
        : `Published frozen version v${res.data.version_number} (${payload.purpose.toUpperCase()})${payload.splitBatchId ? ` · split_batch=${payload.splitBatchId}` : ""}`,
    );
    await loadAll();
  }

  async function handleConfirmMoveFolder(folderId: string, newParentId: string | null) {
    setModalBusy(true);
    setError(null);
    const res = await moveDatasetFolderApi(workspaceId, folderId, newParentId);
    setModalBusy(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to move folder");
      return;
    }
    setMovingFolder(null);
    setNotice(isZh ? `目录「${res.data.name}」已移动。` : `Moved folder "${res.data.name}".`);
    await loadAll();
  }

  async function handleConfirmMoveDataset(datasetId: string, targetFolderId: string) {
    setModalBusy(true);
    setError(null);
    const res = await moveDatasetApi(workspaceId, datasetId, targetFolderId);
    setModalBusy(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to move dataset");
      return;
    }
    setMovingDataset(null);
    setNotice(isZh ? `数据集「${res.data.name}」已移动至目标目录。` : `Moved dataset "${res.data.name}".`);
    await loadAll();
  }

  async function handleRunExport() {
    if (!exportVersion) return;
    setError(null);
    const fieldMapping: Record<string, unknown> = {};
    for (const row of mappingRows) {
      if (!row.targetCol.trim() || !row.sourcePath.trim()) continue;
      if (row.op === "direct") fieldMapping[row.targetCol.trim()] = row.sourcePath.trim();
      else if (row.op === "join")
        fieldMapping[row.targetCol.trim()] = { source: row.sourcePath.trim(), op: "join", delimiter: row.param || "|" };
      else if (row.op === "scale")
        fieldMapping[row.targetCol.trim()] = {
          source: row.sourcePath.trim(),
          op: "scale",
          factor: Number(row.param || 1),
        };
      else if (row.op === "enum_map")
        fieldMapping[row.targetCol.trim()] = {
          source: row.sourcePath.trim(),
          op: "enum_map",
          mapping: parseEnumMapParam(row.param),
        };
    }
    const res = await createExportApi(
      workspaceId,
      exportVersion.id,
      recipeName.trim() || "Training Export",
      exportFmt,
      fieldMapping,
      includeAttachments,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Export failed");
      return;
    }
    if (res.data.job_id) {
      trackJob(res.data.job_id);
    }
    setLatestExport(res.data);
    setNotice(
      isZh
        ? `已创建异步导出任务「${res.data.recipe_name}」，可在「导出历史」或统一异步任务时间线中实时查看进度与下载。`
        : `Queued async export task "${res.data.recipe_name}". Track live progress in Exports or Async Timeline.`,
    );
    setExportVersion(null);
    void refreshJobs();
    await loadAll();
  }

  // Group datasets by folder, applying keyword filter across folder name/desc & dataset name/language/desc
  const folderGroups = useMemo(() => {
    const q = folderSearch.trim().toLowerCase();
    const dsByFolder = new Map<string, DatasetSummary[]>();
    for (const d of datasets) {
      const list = dsByFolder.get(d.folder_id) ?? [];
      list.push(d);
      dsByFolder.set(d.folder_id, list);
    }

    return folders
      .map(folder => {
        const allItems = dsByFolder.get(folder.id) ?? [];
        const folderMatches =
          !q ||
          folder.name.toLowerCase().includes(q) ||
          (folder.description ?? "").toLowerCase().includes(q) ||
          (templateNameById.get(folder.template_id ?? "") ?? "").toLowerCase().includes(q);
        const matchedItems = folderMatches
          ? allItems
          : allItems.filter(
              d =>
                d.name.toLowerCase().includes(q) ||
                d.description.toLowerCase().includes(q) ||
                (d.language ?? "").toLowerCase().includes(q),
            );
        return { folder, items: matchedItems, visible: folderMatches || matchedItems.length > 0 };
      })
      .filter(g => g.visible);
  }, [folders, datasets, folderSearch, templateNameById]);

  const membersFolder = folders.find(f => f.id === membersFolderId) ?? null;

  const selectedFolder = useMemo(
    () => (selectedFolderId ? (folders.find(f => f.id === selectedFolderId) ?? null) : null),
    [folders, selectedFolderId],
  );

  const folderDatasets = useMemo(
    () => (selectedFolder ? datasets.filter(d => d.folder_id === selectedFolder.id) : []),
    [datasets, selectedFolder],
  );

  const folderVersions = useMemo(() => {
    if (!selectedFolder) return [];
    const dsIds = new Set(folderDatasets.map(d => d.id));
    return versions.filter(v => dsIds.has(v.dataset_id));
  }, [versions, folderDatasets, selectedFolder]);

  const folderExports = useMemo(() => {
    if (!selectedFolder) return [];
    const verIds = new Set(folderVersions.map(v => v.id));
    return exportsList.filter(e => verIds.has(e.dataset_version_id));
  }, [exportsList, folderVersions, selectedFolder]);

  const folderStatsById = useMemo(() => {
    const map = new Map<string, { subfolderCount: number; datasetCount: number; versionCount: number; exportCount: number }>();
    const dsByFolder = new Map<string, Set<string>>();
    for (const f of folders) {
      map.set(f.id, { subfolderCount: 0, datasetCount: 0, versionCount: 0, exportCount: 0 });
      dsByFolder.set(f.id, new Set());
    }
    for (const f of folders) {
      if (f.parent_id && map.has(f.parent_id)) {
        map.get(f.parent_id)!.subfolderCount += 1;
      }
    }
    for (const d of datasets) {
      const entry = map.get(d.folder_id);
      if (entry) {
        entry.datasetCount += 1;
        dsByFolder.get(d.folder_id)?.add(d.id);
      }
    }
    const verToFolder = new Map<string, string>();
    for (const v of versions) {
      for (const [fid, dsSet] of dsByFolder.entries()) {
        if (dsSet.has(v.dataset_id)) {
          const entry = map.get(fid);
          if (entry) entry.versionCount += 1;
          verToFolder.set(v.id, fid);
          break;
        }
      }
    }
    for (const exp of exportsList) {
      const fid = verToFolder.get(exp.dataset_version_id);
      if (fid) {
        const entry = map.get(fid);
        if (entry) entry.exportCount += 1;
      }
    }
    return map;
  }, [folders, datasets, versions, exportsList]);

  const expandedFolderTreeRows = useMemo(() => {
    const matchedIds = new Set(folderGroups.map(g => g.folder.id));
    const visibleIds = new Set<string>(matchedIds);
    // Include ancestors of any matched folder so tree structure remains intact during search
    if (folderSearch.trim()) {
      for (const id of matchedIds) {
        let cur = folderById.get(id);
        const seen = new Set<string>();
        while (cur?.parent_id && !seen.has(cur.parent_id)) {
          seen.add(cur.parent_id);
          if (folderById.has(cur.parent_id)) {
            visibleIds.add(cur.parent_id);
            cur = folderById.get(cur.parent_id);
          } else {
            break;
          }
        }
      }
    }

    const childrenMap = new Map<string | null, DatasetFolder[]>();
    for (const f of folders) {
      if (!visibleIds.has(f.id)) continue;
      const key = f.parent_id && visibleIds.has(f.parent_id) ? f.parent_id : null;
      const list = childrenMap.get(key) ?? [];
      list.push(f);
      childrenMap.set(key, list);
    }
    for (const list of childrenMap.values()) {
      list.sort((a, b) => a.name.localeCompare(b.name));
    }

    const out: Array<{ folder: DatasetFolder; depth: number }> = [];
    const visited = new Set<string>();
    function walk(parentId: string | null, depth: number) {
      const children = childrenMap.get(parentId) ?? [];
      for (const f of children) {
        if (visited.has(f.id)) continue;
        visited.add(f.id);
        out.push({ folder: f, depth });
        walk(f.id, depth + 1);
      }
    }
    walk(null, 0);
    return out;
  }, [folders, folderGroups, folderSearch, folderById]);

  const selectedFolderAncestors = useMemo(() => {
    if (!selectedFolder) return [];
    const chain: DatasetFolder[] = [];
    const seen = new Set<string>();
    let cur: DatasetFolder | undefined = selectedFolder;
    while (cur && !seen.has(cur.id)) {
      seen.add(cur.id);
      chain.unshift(cur);
      cur = cur.parent_id ? folderById.get(cur.parent_id) : undefined;
    }
    return chain;
  }, [selectedFolder, folderById]);

  const childFolders = useMemo(
    () => (selectedFolder ? folders.filter(f => f.parent_id === selectedFolder.id) : []),
    [folders, selectedFolder],
  );

  // Full-Page Dataset Item Annotation Canvas (opened in a new tab via ?datasetId=...&itemId=...)
  if (activeCanvasItem) {
    const tpl = templates.find(t => t.id === activeCanvasItem.dataset.template_id) ?? null;
    return (
      <DatasetItemCanvasView
        workspaceId={workspaceId}
        dataset={activeCanvasItem.dataset}
        item={activeCanvasItem.item}
        template={tpl}
        locale={locale}
        onBack={() => setActiveCanvasItem(null)}
        onItemUpdated={updated => {
          setActiveCanvasItem(prev => (prev ? { ...prev, item: updated } : null));
          const draftKey = `${activeCanvasItem.dataset.id}:draft`;
          setItemsByKey(prev => ({
            ...prev,
            [draftKey]: (prev[draftKey] ?? []).map(i =>
              i.source_item_id === updated.source_item_id ? updated : i,
            ),
          }));
        }}
      />
    );
  }

  // Full-page Dataset Version Management
  if (managedDataset) {
    const latestDs = datasets.find(d => d.id === managedDataset.id) ?? managedDataset;
    return (
      <div className="space-y-4">
        <DatasetVersionManagementView
          workspaceId={workspaceId}
          dataset={latestDs}
          versions={versions}
          initialVersionId={deepLinkVersionId}
          locale={locale}
          onBack={() => {
            setManagedDataset(null);
            setDeepLinkVersionId(null);
          }}
          onPublishVersion={openPublishModalForDataset}
          onExportVersion={v => {
            if (!canExport) return;
            setExportVersion(v);
            setRecipeName(`${v.dataset_name}-${v.version_label}`);
            setMappingRows([]);
          }}
        />
        <PublishDatasetVersionModal
          open={Boolean(publishDialog)}
          dataset={publishDialog?.dataset ?? null}
          initialPurpose={publishDialog?.purpose ?? "train"}
          existingVersions={versions
            .filter(v => v.dataset_id === publishDialog?.dataset.id)
            .sort((a, b) => b.version_number - a.version_number)}
          locale={locale}
          busy={modalBusy}
          onClose={() => setPublishDialog(null)}
          onConfirm={handleConfirmPublishVersion}
        />
        <ModalDialog
          open={Boolean(exportVersion)}
          title={
            isZh
              ? `导出冻结版本 · ${exportVersion?.dataset_name ?? ""} ${exportVersion?.version_label ?? ""}`
              : `Export Frozen Version · ${exportVersion?.dataset_name ?? ""} ${exportVersion?.version_label ?? ""}`
          }
          onClose={() => setExportVersion(null)}
          footer={
            <>
              <Button variant="ghost" size="sm" onPress={() => setExportVersion(null)}>
                {isZh ? "取消" : "Cancel"}
              </Button>
              <Button variant="primary" size="sm" onPress={() => void handleRunExport()}>
                <Download className="h-4 w-4" />
                {isZh ? "生成导出文件" : "Generate Export"}
              </Button>
            </>
          }
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "训练方案名称" : "Recipe Name"}</label>
              <Input value={recipeName} onChange={e => setRecipeName(e.target.value)} className="w-full" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "导出格式" : "Format"}</label>
              <CedarSelect
                className="w-full"
                value={exportFmt}
                onChange={val => setExportFmt(val as ExportFormat)}
                options={[
                  { value: "jsonl", label: "JSONL (ZIP)" },
                  { value: "csv", label: "CSV (ZIP)" },
                  { value: "cedar_exchange_v1", label: "CEDAR Exchange v1 (ZIP)" },
                ]}
              />
            </div>
          </div>
          <label className="mt-3 flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-bg px-3.5 py-2.5">
            <div className="space-y-0.5">
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-cedar-ink">
                <Paperclip className="h-3.5 w-3.5 text-cedar-primary" />
                {isZh ? "包含附件（音频等媒体文件）" : "Include attachments (audio/media)"}
              </div>
              <div className="text-[11px] text-cedar-muted">
                {isZh
                  ? "默认输出 .zip 压缩包；开启后将把样本关联的音频等媒体文件一并打包至 attachments/ 目录。"
                  : "Downloads as a .zip archive; when enabled, referenced audio/media files are packed under attachments/."}
              </div>
            </div>
            <Switch
              isSelected={includeAttachments}
              onChange={setIncludeAttachments}
              aria-label={isZh ? "包含附件" : "Include attachments"}
            />
          </label>
        </ModalDialog>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {!selectedFolder ? (
        <>
          {/* LEVEL 1: FOLDER DIRECTORY LANDING PAGE */}
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
                {isZh ? "数据集与目录管理 (Datasets)" : "Datasets & Folder Governance"}
              </h1>
              <p className="mt-1 text-sm text-cedar-muted">
                {isZh
                  ? "每个目录（Folder）独立管理模板绑定、成员权限、数据集、冻结版本与导出历史；点击目录进入管理。"
                  : "Each folder independently manages its bound template, member ACL, datasets, frozen versions, and exports. Select a folder to enter."}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {isAdmin && (
                <Button variant="primary" size="sm" onPress={() => setFolderModal(true)}>
                  <FolderPlus className="h-4 w-4" />
                  {isZh ? "新建目录" : "New Folder"}
                </Button>
              )}
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
          )}
          {notice && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
              {notice}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative w-full sm:w-96">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
              <Input
                value={folderSearch}
                onChange={e => setFolderSearch(e.target.value)}
                placeholder={
                  isZh
                    ? "按目录名、绑定模板、数据集名称或语言搜索..."
                    : "Search folders, bound templates, datasets, or languages..."
                }
                className="w-full pl-8"
              />
            </div>
            <div className="text-xs text-cedar-muted">
              {isZh
                ? `共 ${folders.length} 个可见目录 · ${datasets.length} 个数据集`
                : `${folders.length} accessible folders · ${datasets.length} datasets`}
            </div>
          </div>

          {expandedFolderTreeRows.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-cedar-border bg-cedar-surface py-12 text-center text-sm text-cedar-muted">
              {isZh ? "暂无匹配的目录，点击右上角「新建目录」开始创建。" : "No matching folders found."}
            </div>
          ) : (
            <div className="overflow-hidden rounded-2xl border border-cedar-border bg-cedar-surface shadow-xs divide-y divide-cedar-separator">
              {expandedFolderTreeRows.map(({ folder, depth }) => {
                const boundTplName = folder.template_id ? templateNameById.get(folder.template_id) : null;
                const stats = folderStatsById.get(folder.id) ?? {
                  subfolderCount: 0,
                  datasetCount: 0,
                  versionCount: 0,
                  exportCount: 0,
                };
                return (
                  <div
                    key={folder.id}
                    className={`group flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 transition-colors hover:bg-cedar-surface-subtle ${
                      depth === 0 ? "bg-white" : "bg-cedar-bg/40"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedFolderId(folder.id)}
                      style={{ paddingLeft: `${depth * 28}px` }}
                      className="flex min-w-0 flex-1 items-center gap-3 text-left focus-visible:outline-none"
                    >
                      {depth > 0 && (
                        <span className="inline-block h-5 w-3 shrink-0 border-b-2 border-l-2 border-cedar-border rounded-bl-md -mt-2" />
                      )}
                      <div
                        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
                          depth === 0
                            ? "bg-cedar-primary-soft text-cedar-primary"
                            : "bg-cedar-surface-muted text-cedar-muted group-hover:bg-cedar-primary-soft group-hover:text-cedar-primary"
                        }`}
                      >
                        <Folder className="h-4 w-4" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate text-sm font-bold text-cedar-ink group-hover:text-cedar-primary transition-colors">
                            {folder.name}
                          </span>
                          <span className="rounded bg-cedar-surface-muted px-1.5 py-0.5 font-mono text-[10px] font-semibold text-cedar-subtle">
                            L{depth + 1}
                          </span>
                          {boundTplName ? (
                            <Chip size="sm" variant="soft" color="accent">
                              {boundTplName}
                            </Chip>
                          ) : (
                            <Chip size="sm" variant="soft">
                              {isZh ? "未绑定模板" : "No template"}
                            </Chip>
                          )}
                        </div>
                        {folder.description && (
                          <p className="mt-0.5 truncate text-xs text-cedar-muted">{folder.description}</p>
                        )}
                      </div>
                    </button>

                    <div className="flex flex-wrap items-center gap-3 shrink-0">
                      <div className="flex items-center gap-3 text-xs text-cedar-muted tabular-nums">
                        <span>
                          <strong className="text-cedar-ink">{stats.datasetCount}</strong>{" "}
                          {isZh ? "数据集" : "datasets"}
                        </span>
                        <span>
                          <strong className="text-cedar-ink">{stats.versionCount}</strong>{" "}
                          {isZh ? "版本" : "versions"}
                        </span>
                        <span>
                          <strong className="text-emerald-600">{folder.member_user_ids.length}</strong>{" "}
                          {isZh ? "成员" : "members"}
                        </span>
                      </div>

                      <div className="flex items-center gap-1">
                        {isAdmin && (
                          <>
                            <Button
                              size="sm"
                              variant="ghost"
                              onPress={() => {
                                setNewFolderParent(folder.id);
                                setNewFolderTemplate(folder.template_id ?? "");
                                setFolderModal(true);
                              }}
                            >
                              <FolderPlus className="h-3.5 w-3.5" />
                            </Button>
                            <Button size="sm" variant="ghost" onPress={() => openEditFolderModal(folder)}>
                              <Settings2 className="h-3.5 w-3.5" />
                            </Button>
                            <Button size="sm" variant="ghost" onPress={() => setMovingFolder(folder)}>
                              <FolderInput className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onPress={() => {
                                setMembersFolderId(folder.id);
                                setPickMemberUserId("");
                              }}
                            >
                              <Users className="h-3.5 w-3.5" />
                            </Button>
                          </>
                        )}
                        <Button size="sm" variant="secondary" onPress={() => setSelectedFolderId(folder.id)}>
                          {isZh ? "进入" : "Open"}
                          <ChevronRight className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      ) : (
        <>
          {/* LEVEL 2+: HIERARCHICAL BREADCRUMB + SELECTED FOLDER WORKSPACE */}
          <nav aria-label="Folder Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-xs text-cedar-muted">
            <button
              type="button"
              onClick={() => setSelectedFolderId(null)}
              className="rounded-md px-2 py-1 font-medium hover:bg-cedar-surface-muted hover:text-cedar-ink transition-colors"
            >
              {isZh ? "全部一级目录" : "All Folders"}
            </button>
            {selectedFolderAncestors.map((anc, idx) => {
              const isLast = idx === selectedFolderAncestors.length - 1;
              return (
                <span key={anc.id} className="inline-flex items-center gap-1.5">
                  <ChevronRight className="h-3.5 w-3.5 text-cedar-subtle" />
                  {isLast ? (
                    <span className="rounded-md bg-cedar-primary-soft px-2 py-1 font-semibold text-cedar-primary-hover">
                      {anc.name}
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setSelectedFolderId(anc.id)}
                      className="rounded-md px-2 py-1 font-medium hover:bg-cedar-surface-muted hover:text-cedar-ink transition-colors"
                    >
                      {anc.name}
                    </button>
                  )}
                </span>
              );
            })}
          </nav>

          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-3 min-w-0">
              <Button
                size="sm"
                variant="secondary"
                onPress={() =>
                  setSelectedFolderId(
                    selectedFolder.parent_id && folderById.has(selectedFolder.parent_id)
                      ? selectedFolder.parent_id
                      : null,
                  )
                }
              >
                <ArrowLeft className="h-4 w-4" />
                {selectedFolder.parent_id && folderById.has(selectedFolder.parent_id)
                  ? isZh ? "返回上级" : "Up One Level"
                  : isZh ? "全部目录" : "All Folders"}
              </Button>
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-cedar-primary-soft text-cedar-primary">
                    <Folder className="h-4 w-4" />
                  </div>
                  <h1 className="text-lg font-bold tracking-tight text-cedar-ink">
                    {selectedFolder.name}
                  </h1>
                  {selectedFolder.template_id && templateNameById.get(selectedFolder.template_id) ? (
                    <Chip size="sm" variant="soft" color="accent">
                      {isZh
                        ? `绑定模板：${templateNameById.get(selectedFolder.template_id)}`
                        : `Template: ${templateNameById.get(selectedFolder.template_id)}`}
                    </Chip>
                  ) : (
                    <Chip size="sm" variant="soft">
                      {isZh ? "未绑定默认模板" : "No default template"}
                    </Chip>
                  )}
                  <Chip size="sm" variant="soft" color="success">
                    <Users className="mr-1 inline h-3 w-3" />
                    {selectedFolder.member_user_ids.length} {isZh ? "名目录成员" : "members"}
                  </Chip>
                </div>
                <p className="text-xs text-cedar-muted">
                  {selectedFolder.description ||
                    (isZh
                      ? "当前视图仅展示该目录下的子目录、数据集、冻结版本与导出记录。"
                      : "Scoped exclusively to subfolders, datasets, frozen versions, and exports inside this folder.")}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {isAdmin && (
                <>
                  <Button
                    size="sm"
                    variant="secondary"
                    onPress={() => {
                      setNewFolderParent(selectedFolder.id);
                      setNewFolderTemplate(selectedFolder.template_id ?? "");
                      setFolderModal(true);
                    }}
                  >
                    <FolderPlus className="h-3.5 w-3.5" />
                    {isZh ? "新建子目录" : "New Subfolder"}
                  </Button>
                  <Button size="sm" variant="secondary" onPress={() => openEditFolderModal(selectedFolder)}>
                    <Settings2 className="h-3.5 w-3.5" />
                    {isZh ? "目录配置" : "Folder Config"}
                  </Button>
                  <Button size="sm" variant="secondary" onPress={() => setMovingFolder(selectedFolder)}>
                    <FolderInput className="h-3.5 w-3.5" />
                    {isZh ? "移动目录" : "Move Folder"}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onPress={() => {
                      setMembersFolderId(selectedFolder.id);
                      setPickMemberUserId("");
                    }}
                  >
                    <Users className="h-3.5 w-3.5" />
                    {isZh ? "成员权限" : "Members"}
                  </Button>
                </>
              )}
              <Button size="sm" variant="primary" onPress={() => openCreateDatasetForFolder(selectedFolder)}>
                <PackagePlus className="h-4 w-4" />
                {isZh ? "新建数据集" : "New Dataset"}
              </Button>
            </div>
          </div>

          {/* Direct Child Subfolders (Level 2 / Level 3 Drill-Down) */}
          {childFolders.length > 0 && (
            <section className="space-y-2.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                {isZh ? `下级子目录 (${childFolders.length})` : `Subfolders (${childFolders.length})`}
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {childFolders.map(sub => {
                  const subTplName = sub.template_id ? templateNameById.get(sub.template_id) : null;
                  const subStats = folderStatsById.get(sub.id) ?? {
                    subfolderCount: 0,
                    datasetCount: 0,
                    versionCount: 0,
                    exportCount: 0,
                  };
                  return (
                    <button
                      key={sub.id}
                      type="button"
                      onClick={() => setSelectedFolderId(sub.id)}
                      className="group flex items-center justify-between gap-3 rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3 text-left transition-all hover:border-cedar-primary/60 hover:bg-cedar-primary-soft/20"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-cedar-primary-soft text-cedar-primary">
                          <Folder className="h-4 w-4" />
                        </div>
                        <div className="min-w-0">
                          <div className="truncate text-xs font-bold text-cedar-ink group-hover:text-cedar-primary">
                            {sub.name}
                          </div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-cedar-muted">
                            {subTplName && <span>{subTplName} ·</span>}
                            <span>
                              {subStats.datasetCount} {isZh ? "数据集" : "datasets"}
                            </span>
                            {subStats.subfolderCount > 0 && (
                              <span>
                                · {subStats.subfolderCount} {isZh ? "子目录" : "subfolders"}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      <ChevronRight className="h-4 w-4 shrink-0 text-cedar-subtle transition-transform group-hover:translate-x-0.5 group-hover:text-cedar-primary" />
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
          )}
          {notice && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
              {notice}
            </div>
          )}
          {latestExport && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-200 bg-cedar-primary-soft px-4 py-3 text-sm text-indigo-900">
              <span>
                {latestExport.status === "ready"
                  ? isZh
                    ? `导出文件已就绪：${latestExport.recipe_name}`
                    : `Export ready: ${latestExport.recipe_name}`
                  : isZh
                    ? `导出任务已提交（异步执行中）：${latestExport.recipe_name}`
                    : `Export task queued (running asynchronously): ${latestExport.recipe_name}`}
              </span>
              <div className="flex items-center gap-2">
                {latestExport.job_id && (
                  <Button size="sm" variant="secondary" onPress={() => openTimeline(latestExport.job_id)}>
                    <Clock className="h-3.5 w-3.5" />
                    {isZh ? "查看时间线" : "View Timeline"}
                  </Button>
                )}
                {latestExport.download_url && (
                  <a href={withAttachmentDownload(latestExport.download_url)} download>
                    <Button size="sm" variant="primary">
                      <Download className="h-3.5 w-3.5" />
                      {isZh ? "下载对象存储文件" : "Download Artifact"}
                    </Button>
                  </a>
                )}
              </div>
            </div>
          )}

          <Tabs key={selectedFolder.id} defaultSelectedKey="datasets">
            <Tabs.ListContainer>
              <Tabs.List aria-label="Folder Sections" className="bg-cedar-surface-muted p-1 rounded-xl">
                <Tabs.Tab id="datasets" className="px-4 py-1.5 text-sm font-medium">
                  <Database className="mr-1.5 inline h-4 w-4" />
                  {isZh ? `数据集 (${folderDatasets.length})` : `Datasets (${folderDatasets.length})`}
                  <Tabs.Indicator />
                </Tabs.Tab>
                {canExport && (
                  <Tabs.Tab id="exports" className="px-4 py-1.5 text-sm font-medium">
                    <Download className="mr-1.5 inline h-4 w-4" />
                    {isZh ? `导出历史 (${folderExports.length})` : `Exports (${folderExports.length})`}
                    <Tabs.Indicator />
                  </Tabs.Tab>
                )}
              </Tabs.List>
            </Tabs.ListContainer>

            {/* TAB 1: DATASETS IN THIS FOLDER */}
            <Tabs.Panel id="datasets" className="pt-4">
              {folderDatasets.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-cedar-border bg-cedar-surface py-12 text-center text-xs text-cedar-subtle">
                  {isZh
                    ? "该目录下暂无数据集，点击右上角「新建数据集」开始创建。"
                    : "No datasets in this folder yet. Click 'New Dataset' above to create one."}
                </div>
              ) : (
                <div className="overflow-visible rounded-2xl border border-cedar-border bg-cedar-surface shadow-xs">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-cedar-separator bg-cedar-bg text-cedar-muted">
                        <th className="px-5 py-2.5 font-semibold rounded-tl-2xl">{isZh ? "数据集" : "Dataset"}</th>
                        <th className="px-4 py-2.5 font-semibold">{isZh ? "语言描述" : "Language"}</th>
                        <th className="px-4 py-2.5 font-semibold">{isZh ? "绑定模板" : "Template"}</th>
                        <th className="px-4 py-2.5 font-semibold text-center">{isZh ? "样本数" : "Samples"}</th>
                        <th className="px-4 py-2.5 font-semibold">{isZh ? "创建时间" : "Created"}</th>
                        <th className="px-5 py-2.5 font-semibold text-right rounded-tr-2xl">{isZh ? "操作" : "Actions"}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {folderDatasets.map(d => {
                        const isExpanded = Boolean(expandedDatasets[d.id]);
                        const dsVersions = versions.filter(v => v.dataset_id === d.id);
                        const activeVerId = selectedVersionByDataset[d.id] ?? null;
                        const activeVersion = activeVerId
                          ? (dsVersions.find(v => v.id === activeVerId) ?? null)
                          : null;
                        const cacheKey = `${d.id}:${activeVerId ?? "draft"}`;
                        const dsItems = itemsByKey[cacheKey] ?? [];
                        const isLoadingItems = Boolean(loadingItemsFor[d.id]);
                        const isVersionMenuOpen = openVersionMenuFor === d.id;
                        const isMoreMenuOpen = openMoreMenuFor === d.id;
                        return (
                          <Fragment key={d.id}>
                            <tr className="border-b border-cedar-separator last:border-b-0 hover:bg-cedar-surface-subtle transition-colors">
                              <td className="px-5 py-3">
                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() => void toggleExpandDatasetItems(d)}
                                    title={isZh ? "展开 / 收起样本明细" : "Expand / Collapse items"}
                                    className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-cedar-border bg-white text-cedar-muted transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                                  >
                                    {isExpanded ? (
                                      <ChevronDown className="h-3.5 w-3.5" />
                                    ) : (
                                      <ChevronRight className="h-3.5 w-3.5" />
                                    )}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setManagedDataset(d)}
                                    className="text-left group focus-visible:outline-none"
                                  >
                                    <div className="font-semibold text-cedar-ink group-hover:text-cedar-primary transition-colors">
                                      {d.name}
                                    </div>
                                    <div className="text-[11px] text-cedar-muted">
                                      {d.description || d.id.slice(0, 8)}
                                    </div>
                                  </button>
                                </div>
                              </td>
                              <td className="px-4 py-3">
                                {d.language ? (
                                  <Chip size="sm" variant="soft" color="accent">
                                    <Globe className="mr-1 inline h-3 w-3" />
                                    {d.language}
                                  </Chip>
                                ) : (
                                  <span className="text-cedar-subtle">—</span>
                                )}
                              </td>
                              <td className="px-4 py-3">
                                <Chip size="sm" variant="soft">
                                  {templateNameById.get(d.template_id) ?? d.template_id.slice(0, 8)}
                                </Chip>
                              </td>
                              <td className="px-4 py-3 text-center">
                                <Chip size="sm" variant="soft" color="accent">
                                  {activeVersion ? activeVersion.member_count : d.member_count}
                                </Chip>
                              </td>
                              <td className="px-4 py-3 text-cedar-muted">
                                {new Date(d.created_at).toLocaleDateString()}
                              </td>
                              <td className="px-5 py-3 text-right">
                                <div className="flex items-center justify-end gap-1.5">
                                  {/* Version Switcher Dropdown (Draft + Published Versions) */}
                                  <div className="relative" onClick={e => e.stopPropagation()}>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setOpenMoreMenuFor(null);
                                        setOpenVersionMenuFor(isVersionMenuOpen ? null : d.id);
                                      }}
                                      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                                        activeVersion
                                          ? "border-emerald-200 bg-emerald-50 text-emerald-700 hover:border-emerald-300"
                                          : "border-amber-200 bg-amber-50/80 text-amber-800 hover:border-amber-300"
                                      }`}
                                      title={isZh ? "切换草稿或已发布版本" : "Switch between Draft and Published versions"}
                                    >
                                      {activeVersion ? (
                                        <Lock className="h-3 w-3 shrink-0" />
                                      ) : (
                                        <GitBranch className="h-3 w-3 shrink-0" />
                                      )}
                                      <span>
                                        {activeVersion
                                          ? `${activeVersion.version_label} · ${activeVersion.purpose.toUpperCase()}`
                                          : isZh
                                            ? "草稿 (Draft)"
                                            : "Draft"}
                                      </span>
                                      <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                                    </button>
                                    {isVersionMenuOpen && (
                                      <div className="absolute right-0 top-full z-30 mt-1.5 w-64 rounded-xl border border-cedar-border bg-white p-1.5 text-left shadow-lg">
                                        <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide text-cedar-muted">
                                          {isZh ? "切换查看版本" : "Switch Version"}
                                        </div>
                                        <button
                                          type="button"
                                          onClick={() => void handleSelectDatasetVersion(d, null)}
                                          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs transition-colors ${
                                            !activeVerId
                                              ? "bg-amber-50 font-semibold text-amber-900"
                                              : "text-cedar-ink hover:bg-cedar-surface-subtle"
                                          }`}
                                        >
                                          <div className="flex items-center gap-2 min-w-0">
                                            <Pencil className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                                            <div className="truncate">
                                              <div>{isZh ? "工作区草稿 (Draft)" : "Working Draft"}</div>
                                              <div className="text-[10px] font-normal text-cedar-muted">
                                                {isZh
                                                  ? `${d.member_count} 条样本 · 可编辑`
                                                  : `${d.member_count} items · Editable`}
                                              </div>
                                            </div>
                                          </div>
                                          {!activeVerId && <Check className="h-3.5 w-3.5 shrink-0 text-amber-700" />}
                                        </button>

                                        {dsVersions.length > 0 && (
                                          <div className="my-1 border-t border-cedar-separator" />
                                        )}

                                        {dsVersions.map(v => {
                                          const isSelected = activeVerId === v.id;
                                          return (
                                            <button
                                              key={v.id}
                                              type="button"
                                              onClick={() => void handleSelectDatasetVersion(d, v.id)}
                                              className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs transition-colors ${
                                                isSelected
                                                  ? "bg-emerald-50 font-semibold text-emerald-900"
                                                  : "text-cedar-ink hover:bg-cedar-surface-subtle"
                                              }`}
                                            >
                                              <div className="flex items-center gap-2 min-w-0">
                                                <Lock className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                                                <div className="truncate">
                                                  <div className="flex items-center gap-1.5">
                                                    <span>{v.version_label}</span>
                                                    <span className="rounded bg-cedar-surface-muted px-1 py-0.2 text-[10px] font-medium uppercase text-cedar-muted">
                                                      {v.purpose}
                                                    </span>
                                                  </div>
                                                  <div className="text-[10px] font-normal text-cedar-muted">
                                                    {isZh
                                                      ? `${v.member_count} 条样本 · 只读冻结`
                                                      : `${v.member_count} items · Read-Only`}
                                                  </div>
                                                </div>
                                              </div>
                                              {isSelected && <Check className="h-3.5 w-3.5 shrink-0 text-emerald-700" />}
                                            </button>
                                          );
                                        })}

                                        <div className="my-1 border-t border-cedar-separator" />
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setOpenVersionMenuFor(null);
                                            setManagedDataset(d);
                                          }}
                                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-cedar-primary hover:bg-cedar-primary-soft/50 transition-colors"
                                        >
                                          <GitBranch className="h-3.5 w-3.5" />
                                          {isZh ? "版本管理与血缘..." : "Manage Versions & Lineage..."}
                                        </button>
                                      </div>
                                    )}
                                  </div>

                                  {/* Single Publish Button (choose Train / Test inside modal) */}
                                  <Button
                                    size="sm"
                                    variant="primary"
                                    onPress={() => void openPublishModalForDataset(d.id, "test")}
                                  >
                                    {isZh ? "发布版本" : "Publish"}
                                  </Button>

                                  {/* Compact Overflow Menu for Secondary Actions */}
                                  <div className="relative" onClick={e => e.stopPropagation()}>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setOpenVersionMenuFor(null);
                                        setOpenMoreMenuFor(isMoreMenuOpen ? null : d.id);
                                      }}
                                      title={isZh ? "更多操作" : "More actions"}
                                      className="flex h-8 w-8 items-center justify-center rounded-lg border border-cedar-border bg-white text-cedar-muted hover:border-cedar-primary hover:text-cedar-ink transition-colors"
                                    >
                                      <MoreHorizontal className="h-4 w-4" />
                                    </button>
                                    {isMoreMenuOpen && (
                                      <div className="absolute right-0 top-full z-30 mt-1.5 w-48 rounded-xl border border-cedar-border bg-white p-1.5 text-left shadow-lg">
                                        {activeVersion && canExport && (
                                          <button
                                            type="button"
                                            onClick={() => {
                                              setOpenMoreMenuFor(null);
                                              setExportVersion(activeVersion);
                                              setRecipeName(`${activeVersion.dataset_name}-${activeVersion.version_label}`);
                                              setMappingRows([]);
                                            }}
                                            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-cedar-ink hover:bg-cedar-surface-subtle transition-colors"
                                          >
                                            <Download className="h-3.5 w-3.5 text-cedar-primary" />
                                            {isZh
                                              ? `导出 ${activeVersion.version_label}`
                                              : `Export ${activeVersion.version_label}`}
                                          </button>
                                        )}
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setOpenMoreMenuFor(null);
                                            setManagedDataset(d);
                                          }}
                                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-cedar-ink hover:bg-cedar-surface-subtle transition-colors"
                                        >
                                          <GitBranch className="h-3.5 w-3.5 text-cedar-muted" />
                                          {isZh ? "版本管理与血缘" : "Versions & Lineage"}
                                        </button>
                                        {folders.length > 1 && (
                                          <button
                                            type="button"
                                            onClick={() => {
                                              setOpenMoreMenuFor(null);
                                              setMovingDataset(d);
                                            }}
                                            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-cedar-ink hover:bg-cedar-surface-subtle transition-colors"
                                          >
                                            <FolderInput className="h-3.5 w-3.5 text-cedar-muted" />
                                            {isZh ? "移动到其他目录" : "Move to Folder"}
                                          </button>
                                        )}
                                      </div>
                                    )}
                                  </div>
                                </div>
                              </td>
                            </tr>
                            {isExpanded && (
                              <tr className="border-b border-cedar-separator bg-cedar-bg/60">
                                <td colSpan={6} className="px-6 py-3">
                                  {isLoadingItems ? (
                                    <div className="flex items-center gap-2 py-3 text-xs text-cedar-muted">
                                      <Loader2 className="h-3.5 w-3.5 animate-spin text-cedar-primary" />
                                      {isZh ? "正在加载样本列表..." : "Loading dataset items..."}
                                    </div>
                                  ) : dsItems.length === 0 ? (
                                    <div className="py-3 text-xs text-cedar-subtle">
                                      {isZh ? "该版本暂无样本" : "No items in this version yet"}
                                    </div>
                                  ) : (
                                    <div className="space-y-2">
                                      <div className="flex flex-wrap items-center justify-between gap-2">
                                        <div className="flex items-center gap-2 text-[11px] font-semibold text-cedar-muted">
                                          {activeVersion ? (
                                            <>
                                              <Lock className="h-3.5 w-3.5 text-emerald-600" />
                                              <span>
                                                {isZh
                                                  ? `已发布冻结版本 ${activeVersion.version_label} (${activeVersion.purpose.toUpperCase()}) · 共 ${dsItems.length} 条样本（整体只读）`
                                                  : `Published Frozen Version ${activeVersion.version_label} (${activeVersion.purpose.toUpperCase()}) · ${dsItems.length} items (Read-Only)`}
                                              </span>
                                            </>
                                          ) : (
                                            <>
                                              <Pencil className="h-3.5 w-3.5 text-amber-600" />
                                              <span>
                                                {isZh
                                                  ? `工作区草稿样本（共 ${dsItems.length} 条 · 整体草稿可编辑，发布后冻结为新版本）`
                                                  : `Working Draft Items (${dsItems.length} · Entire working draft is editable until published as a frozen version)`}
                                              </span>
                                            </>
                                          )}
                                        </div>
                                        {activeVersion && (
                                          <div className="flex items-center gap-2">
                                            {canExport && (
                                              <button
                                                type="button"
                                                onClick={() => {
                                                  setExportVersion(activeVersion);
                                                  setRecipeName(`${activeVersion.dataset_name}-${activeVersion.version_label}`);
                                                  setMappingRows([]);
                                                }}
                                                className="inline-flex items-center gap-1 rounded-md border border-cedar-border bg-white px-2 py-1 text-[11px] font-medium text-cedar-ink hover:border-cedar-primary hover:text-cedar-primary transition-colors"
                                              >
                                                <Download className="h-3 w-3" />
                                                {isZh ? "导出此版本" : "Export Version"}
                                              </button>
                                            )}
                                            <button
                                              type="button"
                                              onClick={() => void handleSelectDatasetVersion(d, null)}
                                              className="inline-flex items-center gap-1 rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800 hover:border-amber-300 transition-colors"
                                            >
                                              <Pencil className="h-3 w-3" />
                                              {isZh ? "切回草稿编辑" : "Switch to Draft"}
                                            </button>
                                          </div>
                                        )}
                                      </div>
                                      <div className="divide-y divide-cedar-separator rounded-xl border border-cedar-border bg-white overflow-hidden">
                                        {dsItems.map(item => {
                                          const isDraft = !activeVersion && item.status === "draft";
                                          const itemHref = activeVersion
                                            ? `/datasets?datasetId=${encodeURIComponent(d.id)}&versionId=${encodeURIComponent(activeVersion.id)}&itemId=${encodeURIComponent(item.source_item_id)}`
                                            : `/datasets?datasetId=${encodeURIComponent(d.id)}&itemId=${encodeURIComponent(item.source_item_id)}`;
                                          return (
                                            <div
                                              key={item.source_item_id}
                                              className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 hover:bg-cedar-surface-subtle transition-colors"
                                            >
                                              <div className="flex flex-wrap items-center gap-2 min-w-0">
                                                <span className="font-mono text-xs font-bold text-cedar-ink">
                                                  {item.stable_sample_key}
                                                </span>
                                                {isDraft ? (
                                                  <Chip size="sm" variant="soft" color="warning">
                                                    {isZh ? "草稿 · 可编辑" : "Draft · Editable"}
                                                  </Chip>
                                                ) : (
                                                  <Chip size="sm" variant="soft" color="success">
                                                    <Lock className="mr-1 inline h-3 w-3" />
                                                    {isZh
                                                      ? `已发布 ${activeVersion?.version_label ?? item.published_version_label ?? ""} · 只读`
                                                      : `Published ${activeVersion?.version_label ?? item.published_version_label ?? ""} · Read-Only`}
                                                  </Chip>
                                                )}
                                                {item.draft_version > 0 && isDraft && (
                                                  <span className="font-mono text-[10px] text-cedar-muted">
                                                    draft v{item.draft_version}
                                                  </span>
                                                )}
                                              </div>
                                              <a
                                                href={itemHref}
                                                target="_blank"
                                                rel="noopener noreferrer"
                                                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                                                  isDraft
                                                    ? "bg-cedar-primary text-white hover:bg-cedar-primary-hover"
                                                    : "border border-cedar-border bg-cedar-surface text-cedar-ink hover:border-cedar-primary hover:text-cedar-primary"
                                                }`}
                                              >
                                                {isDraft ? (
                                                  <>
                                                    <Pencil className="h-3.5 w-3.5" />
                                                    {isZh ? "新标签页编辑画布" : "Edit in Canvas"}
                                                  </>
                                                ) : (
                                                  <>
                                                    <Eye className="h-3.5 w-3.5" />
                                                    {isZh ? "新标签页查看画布" : "View Canvas"}
                                                  </>
                                                )}
                                                <ExternalLink className="h-3 w-3 opacity-80" />
                                              </a>
                                            </div>
                                          );
                                        })}
                                      </div>
                                    </div>
                                  )}
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Tabs.Panel>

            {/* TAB 2: EXPORTS IN THIS FOLDER */}
            <Tabs.Panel id="exports" className="pt-4">
              <PaginatedTable
                rows={folderExports}
                rowKey={e => e.id}
                columns={[
              {
                key: "recipe",
                header: isZh ? "导出方案" : "Recipe",
                render: r => (
                  <div>
                    <div className="font-semibold text-cedar-ink">{r.recipe_name}</div>
                    <div className="font-mono text-[11px] text-cedar-muted">
                      {r.manifest_digest.slice(0, 14)}…
                    </div>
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
                  const color =
                    r.status === "ready"
                      ? "success"
                      : r.status === "failed"
                        ? "danger"
                        : r.status === "running"
                          ? "accent"
                          : "warning";
                  return (
                    <div className="space-y-1">
                      <div className="flex items-center gap-1.5">
                        <Chip size="sm" variant="soft" color={color}>
                          {r.status}
                        </Chip>
                        <span className="font-mono text-[11px] text-cedar-muted">{pct}%</span>
                      </div>
                      {r.error_message && (
                        <div className="max-w-[180px] truncate text-[11px] text-red-600" title={r.error_message}>
                          {r.error_message}
                        </div>
                      )}
                    </div>
                  );
                },
              },
              {
                key: "download",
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
            ]}
            locale={locale}
            searchPlaceholder={isZh ? "搜索导出方案..." : "Search export recipes..."}
            searchFilter={(r, q) =>
              r.recipe_name.toLowerCase().includes(q) ||
              (r.requested_by_username ?? "").toLowerCase().includes(q)
            }
          />
            </Tabs.Panel>
          </Tabs>
        </>
      )}

      {/* New Folder Modal */}
      <ModalDialog
        open={folderModal}
        title={isZh ? "新建数据集目录" : "New Dataset Folder"}
        onClose={() => setFolderModal(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setFolderModal(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!newFolderName.trim() || !newFolderTemplate}
              onPress={() => void handleCreateFolder()}
            >
              {isZh ? "创建" : "Create"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "目录名称" : "Folder Name"}</label>
            <Input value={newFolderName} onChange={e => setNewFolderName(e.target.value)} placeholder="e.g. Speech Data" className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "目录描述" : "Description"}</label>
            <Input
              value={newFolderDesc}
              onChange={e => setNewFolderDesc(e.target.value)}
              placeholder={isZh ? "说明该目录存放的数据用途与规范..." : "Describe datasets stored in this folder..."}
              className="w-full"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh ? "绑定模板 *" : "Bound Template *"}
            </label>
            <CedarSelect
              className="w-full"
              value={newFolderTemplate}
              onChange={setNewFolderTemplate}
              placeholder={isZh ? "请选择模板（必选）..." : "Select a template (required)..."}
              options={templates.map(t => ({ value: t.id, label: t.name }))}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "父目录（可选）" : "Parent Folder (optional)"}</label>
            <CedarSelect
              className="w-full"
              value={newFolderParent}
              onChange={setNewFolderParent}
              placeholder={isZh ? "根目录" : "Root folder"}
              options={folders.map(f => ({ value: f.id, label: getFolderPath(f.id) }))}
            />
          </div>
        </div>
      </ModalDialog>

      {/* Edit Folder Config Modal (Admin Only) */}
      <ModalDialog
        open={Boolean(editFolder)}
        title={isZh ? `编辑目录配置 · ${editFolder?.name ?? ""}` : `Folder Configuration · ${editFolder?.name ?? ""}`}
        subtitle={isZh ? "管理员可随时修改目录名称、描述和默认绑定的模板。" : "Admins can update folder name, description, and default bound template."}
        onClose={() => setEditFolder(null)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setEditFolder(null)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!editFolderName.trim() || !editFolderTemplate}
              onPress={() => void handleSaveFolderConfig()}
            >
              {isZh ? "保存配置" : "Save Config"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "目录名称" : "Folder Name"}</label>
            <Input value={editFolderName} onChange={e => setEditFolderName(e.target.value)} className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "目录描述" : "Description"}</label>
            <Input value={editFolderDesc} onChange={e => setEditFolderDesc(e.target.value)} className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh ? "绑定模板 *" : "Bound Template *"}
            </label>
            <CedarSelect
              className="w-full"
              value={editFolderTemplate}
              onChange={setEditFolderTemplate}
              placeholder={isZh ? "请选择模板（必选）..." : "Select a template (required)..."}
              options={templates.map(t => ({ value: t.id, label: t.name }))}
            />
          </div>
        </div>
      </ModalDialog>

      {/* Folder-Level Member Access Control Modal (Admin Only) */}
      <ModalDialog
        open={Boolean(membersFolder)}
        title={isZh ? `目录成员权限 · ${membersFolder?.name ?? ""}` : `Folder Members · ${membersFolder?.name ?? ""}`}
        subtitle={
          isZh
            ? "成员权限控制在 Folder 级别：以下成员拥有该目录及其下所有数据集的读写权限。"
            : "Access control is enforced at the Folder level: members below can read and write all datasets under this folder."
        }
        onClose={() => setMembersFolderId(null)}
        footer={
          <Button variant="primary" size="sm" onPress={() => setMembersFolderId(null)}>
            {isZh ? "完成" : "Done"}
          </Button>
        }
      >
        {membersFolder && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <CedarSelect
                size="sm"
                className="flex-1"
                value={pickMemberUserId}
                onChange={setPickMemberUserId}
                placeholder={isZh ? "选择工作区成员赋予读写权限..." : "Select workspace member to grant access..."}
                options={wsMembers
                  .filter(m => !membersFolder.member_user_ids.includes(m.user_id))
                  .map(m => ({ value: m.user_id, label: m.username }))}
              />
              <Button size="sm" variant="primary" isDisabled={!pickMemberUserId} onPress={() => void handleGrantFolderMember()}>
                <UserPlus className="h-3.5 w-3.5" />
                {isZh ? "添加成员" : "Add"}
              </Button>
            </div>

            <div className="space-y-2">
              <div className="text-xs font-semibold text-cedar-muted">
                {isZh
                  ? `已授权成员 (${membersFolder.member_user_ids.length})`
                  : `Authorized Members (${membersFolder.member_user_ids.length})`}
              </div>
              {membersFolder.member_user_ids.length === 0 ? (
                <div className="rounded-xl border border-dashed border-cedar-border bg-cedar-bg py-5 text-center text-xs text-cedar-subtle">
                  {isZh ? "暂无显式目录成员（仅工作区管理员可见）" : "No explicit folder members (visible to workspace admins only)"}
                </div>
              ) : (
                <div className="space-y-1.5">
                  {membersFolder.member_user_ids.map(uid => (
                    <div
                      key={uid}
                      className="flex items-center justify-between rounded-xl border border-cedar-separator bg-cedar-bg px-3.5 py-2 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-cedar-ink">{memberById.get(uid) ?? uid.slice(0, 8)}</span>
                        <Chip size="sm" variant="soft" color="success">
                          {isZh ? "目录读写" : "Read / Write"}
                        </Chip>
                      </div>
                      <Button
                        isIconOnly
                        size="sm"
                        variant="ghost"
                        aria-label="Revoke member"
                        onPress={() => void handleRevokeFolderMember(membersFolder.id, uid)}
                      >
                        <UserMinus className="h-3.5 w-3.5 text-red-500" />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </ModalDialog>

      {/* New Dataset Modal (with Language Description + Folder Template Inheritance) */}
      <ModalDialog
        open={dsModal}
        title={isZh ? "新建数据集" : "New Dataset"}
        onClose={() => setDsModal(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setDsModal(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!newDsName.trim() || !newDsFolder || !newDsLanguage.trim() || !(newDsTemplate || folderById.get(newDsFolder)?.template_id)}
              onPress={() => void handleCreateDataset()}
            >
              {isZh ? "创建数据集" : "Create Dataset"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "数据集名称" : "Name"}</label>
            <Input value={newDsName} onChange={e => setNewDsName(e.target.value)} placeholder="e.g. ASR Clean Set" className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh ? "语言描述（必填）" : "Language Description (required)"}
            </label>
            <Input
              value={newDsLanguage}
              onChange={e => setNewDsLanguage(e.target.value)}
              placeholder={isZh ? "例如：zh-CN 普通话 / en-US / 中英双语 / id-ID" : "e.g. zh-CN Mandarin / en-US / Multilingual"}
              className="w-full"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "所属目录" : "Folder"}</label>
            <CedarSelect
              className="w-full"
              value={newDsFolder}
              onChange={fid => {
                setNewDsFolder(fid);
                const f = folderById.get(fid);
                if (f?.template_id) setNewDsTemplate(f.template_id);
              }}
              options={folders.map(f => ({ value: f.id, label: getFolderPath(f.id) }))}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh ? "绑定模板（默认继承目录模板）" : "Template (inherits folder default)"}
            </label>
            <CedarSelect
              className="w-full"
              value={newDsTemplate}
              onChange={setNewDsTemplate}
              options={templates.map(t => ({ value: t.id, label: t.name }))}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "数据集说明" : "Description"}</label>
            <Input value={newDsDesc} onChange={e => setNewDsDesc(e.target.value)} className="w-full" />
          </div>
        </div>
      </ModalDialog>

      {/* Export Modal */}
      <ModalDialog
        open={Boolean(exportVersion)}
        title={
          isZh
            ? `导出冻结版本 · ${exportVersion?.dataset_name ?? ""} ${exportVersion?.version_label ?? ""}`
            : `Export Frozen Version · ${exportVersion?.dataset_name ?? ""} ${exportVersion?.version_label ?? ""}`
        }
        subtitle={
          isZh
            ? "可选配置字段反映射规则（例如将多音频数组拼回分隔符列），无需手写 JSON。"
            : "Optionally configure reverse field mapping rules visually without writing JSON."
        }
        maxWidthClass="max-w-2xl"
        onClose={() => setExportVersion(null)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setExportVersion(null)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" onPress={() => void handleRunExport()}>
              <Download className="h-4 w-4" />
              {isZh ? "生成导出文件" : "Generate Export"}
            </Button>
          </>
        }
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "训练方案名称" : "Recipe Name"}</label>
            <Input value={recipeName} onChange={e => setRecipeName(e.target.value)} className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "导出格式" : "Format"}</label>
            <CedarSelect
              className="w-full"
              value={exportFmt}
              onChange={val => setExportFmt(val as ExportFormat)}
              options={[
                { value: "jsonl", label: "JSONL (ZIP)" },
                { value: "csv", label: "CSV (ZIP)" },
                { value: "cedar_exchange_v1", label: "CEDAR Exchange v1 (ZIP)" },
              ]}
            />
          </div>
        </div>

        <label className="mt-3 flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-bg px-3.5 py-2.5">
          <div className="space-y-0.5">
            <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-cedar-ink">
              <Paperclip className="h-3.5 w-3.5 text-cedar-primary" />
              {isZh ? "包含附件（音频等媒体文件）" : "Include attachments (audio/media)"}
            </div>
            <div className="text-[11px] text-cedar-muted">
              {isZh
                ? "默认输出 .zip 压缩包；开启后将把样本关联的音频等媒体文件一并打包至 attachments/ 目录。"
                : "Downloads as a .zip archive; when enabled, referenced audio/media files are packed under attachments/."}
            </div>
          </div>
          <Switch
            isSelected={includeAttachments}
            onChange={setIncludeAttachments}
            aria-label={isZh ? "包含附件" : "Include attachments"}
          />
        </label>

        <div className="space-y-2 pt-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-cedar-muted">
              {isZh
                ? "字段反映射规则（留空则按标准规范字段导出）"
                : "Reverse Field Mapping Rules (leave empty for canonical output)"}
            </span>
            <Button
              size="sm"
              variant="secondary"
              onPress={() =>
                setMappingRows(prev => [...prev, { targetCol: "", sourcePath: "", op: "direct", param: "" }])
              }
            >
              <Plus className="h-3.5 w-3.5" />
              {isZh ? "添加规则" : "Add Rule"}
            </Button>
          </div>

          {mappingRows.map((row, idx) => (
            <div key={idx} className="grid grid-cols-12 items-center gap-2 rounded-xl border border-cedar-separator p-2.5">
              <Input
                className="col-span-3"
                placeholder={isZh ? "输出列名" : "Target col"}
                value={row.targetCol}
                onChange={e =>
                  setMappingRows(prev => prev.map((r, i) => (i === idx ? { ...r, targetCol: e.target.value } : r)))
                }
              />
              <Input
                className="col-span-4"
                placeholder="e.g. input.audios"
                value={row.sourcePath}
                onChange={e =>
                  setMappingRows(prev => prev.map((r, i) => (i === idx ? { ...r, sourcePath: e.target.value } : r)))
                }
              />
              <CedarSelect
                size="sm"
                className="col-span-2 w-full"
                value={row.op}
                onChange={val =>
                  setMappingRows(prev =>
                    prev.map((r, i) => (i === idx ? { ...r, op: val as ReverseMappingRow["op"] } : r)),
                  )
                }
                options={[
                  { value: "direct", label: isZh ? "直出" : "Direct" },
                  { value: "join", label: isZh ? "拼接" : "Join" },
                  { value: "scale", label: isZh ? "缩放" : "Scale" },
                  { value: "enum_map", label: isZh ? "枚举映射" : "Enum Map" },
                ]}
              />
              <Input
                className="col-span-2"
                placeholder={
                  row.op === "join"
                    ? "|"
                    : row.op === "scale"
                      ? "1000"
                      : row.op === "enum_map"
                        ? "1=pass,0=fail"
                        : "—"
                }
                disabled={row.op === "direct"}
                value={row.param}
                onChange={e =>
                  setMappingRows(prev => prev.map((r, i) => (i === idx ? { ...r, param: e.target.value } : r)))
                }
              />
              <Button
                isIconOnly
                size="sm"
                variant="ghost"
                onPress={() => setMappingRows(prev => prev.filter((_, i) => i !== idx))}
                aria-label="Remove rule"
              >
                <Trash2 className="h-3.5 w-3.5 text-red-500" />
              </Button>
            </div>
          ))}
        </div>
      </ModalDialog>

      <PublishDatasetVersionModal
        open={Boolean(publishDialog)}
        dataset={publishDialog?.dataset ?? null}
        initialPurpose={publishDialog?.purpose ?? "train"}
        existingVersions={versions
          .filter(v => v.dataset_id === publishDialog?.dataset.id)
          .sort((a, b) => b.version_number - a.version_number)}
        locale={locale}
        busy={modalBusy}
        onClose={() => setPublishDialog(null)}
        onConfirm={handleConfirmPublishVersion}
      />

      <MoveFolderModal
        open={Boolean(movingFolder)}
        folder={movingFolder}
        folders={folders}
        getFolderPath={getFolderPath}
        locale={locale}
        busy={modalBusy}
        onClose={() => setMovingFolder(null)}
        onConfirm={handleConfirmMoveFolder}
      />

      <MoveDatasetModal
        open={Boolean(movingDataset)}
        dataset={movingDataset}
        folders={folders}
        getFolderPath={getFolderPath}
        locale={locale}
        busy={modalBusy}
        onClose={() => setMovingDataset(null)}
        onConfirm={handleConfirmMoveDataset}
      />
    </div>
  );
}
