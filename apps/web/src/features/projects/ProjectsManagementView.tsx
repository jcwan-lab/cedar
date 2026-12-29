import { useEffect, useState } from "react";
import { Button, Input } from "@heroui/react";
import { Eye, FolderKanban, Plus } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import {
  listWorkspaceGroups,
  listWorkspaceMembers,
  type WorkspaceGroupRecord,
  type WorkspaceMemberRecord,
} from "../../core/api/acl";
import { fetchWorkspaceTemplates } from "../../core/api/templates";
import {
  bindProjectGroupRoleApi,
  bindProjectMemberRoleApi,
  configureBatchStepsApi,
  createBatchApi,
  createProjectApi,
  fetchProjectRolesApi,
  fetchWorkspaceProjects,
  type ProjectRolesRecord,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type { TemplateItem } from "../../core/types/templates";
import type { ProjectSummary } from "../../core/types/workflow";
import { ProjectManagementDetailView } from "./ProjectManagementDetailView";

interface ProjectsManagementViewProps {
  workspaceId: string;
  locale: Locale;
}

export function ProjectsManagementView({ workspaceId, locale }: ProjectsManagementViewProps) {
  const isZh = locale === "zh-CN";
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [selectedProject, setSelectedProject] = useState<ProjectSummary | null>(null);
  const [roles, setRoles] = useState<ProjectRolesRecord | null>(null);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [members, setMembers] = useState<WorkspaceMemberRecord[]>([]);
  const [groups, setGroups] = useState<WorkspaceGroupRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [detailEpoch, setDetailEpoch] = useState(0);

  // Create Project Modal
  const [projModal, setProjModal] = useState(false);
  const [projName, setProjName] = useState("");
  const [projDesc, setProjDesc] = useState("");

  // Create Batch Modal
  const [batchModal, setBatchModal] = useState(false);
  const [batchName, setBatchName] = useState("");
  const [batchTemplateVer, setBatchTemplateVer] = useState("");
  const [includeReview, setIncludeReview] = useState(true);
  const [includeAcceptance, setIncludeAcceptance] = useState(true);

  async function loadProjects() {
    setError(null);
    const [pRes, tRes] = await Promise.all([
      fetchWorkspaceProjects(workspaceId),
      fetchWorkspaceTemplates(workspaceId),
    ]);
    if (pRes.ok) {
      setProjects(pRes.data);
      const urlProjectId = new URLSearchParams(window.location.search).get("projectId");
      if (urlProjectId && !selectedProject) {
        const match = pRes.data.find(p => p.id === urlProjectId);
        if (match) setSelectedProject(match);
      }
    } else setError(pRes.error?.message ?? "Failed to load projects");
    if (tRes.ok) {
      setTemplates(tRes.data);
      const firstPub = tRes.data.flatMap(t => t.versions).find(v => v.status === "published");
      if (firstPub && !batchTemplateVer) setBatchTemplateVer(firstPub.id);
    }
  }

  async function loadProjectDetail(proj: ProjectSummary) {
    setError(null);
    const [rRes, mRes, gRes] = await Promise.all([
      fetchProjectRolesApi(workspaceId, proj.id),
      listWorkspaceMembers(workspaceId),
      listWorkspaceGroups(workspaceId),
    ]);
    if (rRes.ok) setRoles(rRes.data);
    if (mRes.ok) setMembers(mRes.data);
    if (gRes.ok) setGroups(gRes.data);
  }

  useEffect(() => {
    void loadProjects();
  }, [workspaceId]);

  useEffect(() => {
    if (selectedProject) void loadProjectDetail(selectedProject);
  }, [selectedProject?.id]);

  async function handleCreateProject() {
    if (!projName.trim()) return;
    const res = await createProjectApi(workspaceId, { name: projName.trim(), description: projDesc.trim() });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create project");
      return;
    }
    setProjModal(false);
    setProjName("");
    setProjDesc("");
    await loadProjects();
  }

  async function handleCreateBatch() {
    if (!selectedProject || !batchName.trim() || !batchTemplateVer) return;
    const res = await createBatchApi(workspaceId, selectedProject.id, {
      name: batchName.trim(),
      template_version_id: batchTemplateVer,
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create batch");
      return;
    }
    const steps: Array<{
      name: string;
      kind: "annotate" | "review" | "acceptance";
      allowed_role: "annotator" | "reviewer" | "project_admin";
      allow_self_review?: boolean;
    }> = [{ name: "Annotate", kind: "annotate", allowed_role: "annotator" }];
    if (includeReview) {
      steps.push({ name: "Review", kind: "review", allowed_role: "reviewer", allow_self_review: false });
    }
    if (includeAcceptance) {
      steps.push({ name: "Acceptance", kind: "acceptance", allowed_role: "reviewer", allow_self_review: false });
    }
    await configureBatchStepsApi(workspaceId, res.data.id, steps);
    setBatchModal(false);
    setBatchName("");
    setDetailEpoch(e => e + 1);
  }

  // Full-Page Project Management Workspace (Overview / Tasks & Data / Metrics / Export / Members)
  if (selectedProject) {
    return (
      <>
        <span hidden id={"nav-target-"+selectedProject.id}/>
        <ProjectManagementDetailView
          key={`${selectedProject.id}-${detailEpoch}`}
          workspaceId={workspaceId}
          project={selectedProject}
          locale={locale}
          members={members}
          groups={groups}
          roles={roles}
          onBack={() => setSelectedProject(null)}
          onOpenNewBatch={() => setBatchModal(true)}
          onProjectUpdated={updated => {
            setSelectedProject(updated);
            setProjects(prev => prev.map(p => (p.id === updated.id ? updated : p)));
          }}
          onBindMemberRole={async (userId, role) => {
            await bindProjectMemberRoleApi(workspaceId, selectedProject.id, { user_id: userId, role });
            await loadProjectDetail(selectedProject);
          }}
          onBindGroupRole={async (groupId, role) => {
            await bindProjectGroupRoleApi(workspaceId, selectedProject.id, { group_id: groupId, role });
            await loadProjectDetail(selectedProject);
          }}
        />

        <ModalDialog
          open={batchModal}
          title={isZh ? "新建标注批次" : "Create Annotation Batch"}
          onClose={() => setBatchModal(false)}
          footer={
            <>
              <Button variant="ghost" size="sm" onPress={() => setBatchModal(false)}>
                {isZh ? "取消" : "Cancel"}
              </Button>
              <Button
                variant="primary"
                size="sm"
                isDisabled={!batchName.trim() || !batchTemplateVer}
                onPress={() => void handleCreateBatch()}
              >
                {isZh ? "创建批次" : "Create Batch"}
              </Button>
            </>
          }
        >
          <div className="space-y-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "批次名称" : "Batch Name"}</label>
              <Input value={batchName} onChange={e => setBatchName(e.target.value)} placeholder="e.g. Batch 02" className="w-full" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "绑定已发布模板版本" : "Published Template Version"}</label>
              <CedarSelect
                className="w-full"
                value={batchTemplateVer}
                onChange={setBatchTemplateVer}
                options={templates.flatMap(t =>
                  t.versions
                    .filter(v => v.status === "published")
                    .map(v => ({ value: v.id, label: `${t.name} · v${v.version}` })),
                )}
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-cedar-ink cursor-pointer">
              <input
                type="checkbox"
                checked={includeReview}
                onChange={e => setIncludeReview(e.target.checked)}
                className="h-3.5 w-3.5 accent-indigo-600 rounded"
              />
              {isZh ? "包含审核步骤（Review）" : "Include Review step"}
            </label>
            <label className="flex items-center gap-2 text-xs text-cedar-ink cursor-pointer">
              <input
                type="checkbox"
                checked={includeAcceptance}
                onChange={e => setIncludeAcceptance(e.target.checked)}
                className="h-3.5 w-3.5 accent-indigo-600 rounded"
              />
              {isZh ? "包含验收步骤（Acceptance，完整三步：标注 → 审核 → 验收）" : "Include Acceptance step (Annotate → Review → Acceptance)"}
            </label>
          </div>
        </ModalDialog>
      </>
    );
  }

  // Top-Level Projects Table
  const projectColumns: TableColumnDef<ProjectSummary>[] = [
    {
      key: "name",
      header: isZh ? "项目名称" : "Project",
      render: p => (
        <button
          type="button"
          onClick={() => setSelectedProject(p)}
          className="flex items-center gap-2.5 text-left group focus-visible:outline-none"
        >
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-cedar-primary-soft text-cedar-primary">
            <FolderKanban className="h-4 w-4" />
          </div>
          <div>
            <div className="font-semibold text-cedar-ink group-hover:text-cedar-primary transition-colors">
              {p.name}
            </div>
            <div className="text-xs text-cedar-muted">{p.description || p.id.slice(0, 8)}</div>
          </div>
        </button>
      ),
    },
    {
      key: "created",
      header: isZh ? "创建时间" : "Created",
      render: p => <span className="text-xs text-cedar-muted">{new Date(p.created_at).toLocaleDateString()}</span>,
    },
    {
      key: "actions",
      header: isZh ? "操作" : "Action",
      align: "right",
      render: p => (
        <Button size="sm" variant="primary" onPress={() => setSelectedProject(p)}>
          <Eye className="h-4 w-4" />
          {isZh ? "进入管理" : "Manage"}
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
            {isZh ? "项目管理 (Projects)" : "Project Management"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "点击项目或“进入管理”全页打开该项目，切换 Overview、Tasks & Data、Metrics、Export 与成员角色。"
              : "Click a project or Manage to open its full-page workspace with Overview, Tasks & Data, Metrics, and Export."}
          </p>
        </div>
        <Button variant="primary" size="sm" onPress={() => setProjModal(true)}>
          <Plus className="h-4 w-4" />
          {isZh ? "新建项目" : "New Project"}
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      <PaginatedTable
        rows={projects}
        rowKey={p => p.id}
        columns={projectColumns}
        locale={locale}
        searchPlaceholder={isZh ? "搜索项目名称..." : "Search projects..."}
        searchFilter={(p, q) => p.name.toLowerCase().includes(q)}
      />

      <ModalDialog
        open={projModal}
        title={isZh ? "新建标注项目" : "Create Project"}
        onClose={() => setProjModal(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setProjModal(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={!projName.trim()} onPress={() => void handleCreateProject()}>
              {isZh ? "创建项目" : "Create Project"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "项目名称" : "Project Name"}</label>
            <Input value={projName} onChange={e => setProjName(e.target.value)} placeholder="e.g. ASR QA 2026" className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "项目说明" : "Description"}</label>
            <Input value={projDesc} onChange={e => setProjDesc(e.target.value)} className="w-full" />
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
