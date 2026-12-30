import { useEffect, useState } from "react";
import { Button, Input } from "@heroui/react";
import { Eye, FolderKanban, Plus } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import {
  listWorkspaceGroups,
  type WorkspaceGroupRecord,
} from "../../core/api/acl";
import {
  configureBatchStepsApi,
  createBatchApi,
  createProjectApi,
  fetchWorkflowOptionsApi,
  fetchWorkspaceProjects,
  type Participant,
  type WorkflowOptions,
  type WorkflowStepInput,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type { ProjectSummary } from "../../core/types/workflow";
import { StepParticipants, emptyAssignment, eligibleMembers } from "./StepParticipants";
import { ProjectManagementDetailView } from "./ProjectManagementDetailView";

interface ProjectsManagementViewProps {
  workspaceId: string;
  isWorkspaceAdmin: boolean;
  locale: Locale;
}

export function ProjectsManagementView({ workspaceId, locale, isWorkspaceAdmin }: ProjectsManagementViewProps) {
  const isZh = locale === "zh-CN";
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [selectedProject, setSelectedProject] = useState<ProjectSummary | null>(null);
  const [templates, setTemplates] = useState<WorkflowOptions["templates"]>([]);
  const [members, setMembers] = useState<Participant[]>([]);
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

  const [activeBatch, setActiveBatch] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [assignments, setAssignments] = useState(() => ({
    annotate: emptyAssignment(), review: emptyAssignment(), acceptance: emptyAssignment(),
  }));
  const steps: WorkflowStepInput[] = [{ name: "Annotate", kind: "annotate", ...assignments.annotate }];
  if (includeReview) steps.push({ name: "Review", kind: "review", ...assignments.review });
  if (includeAcceptance) steps.push({ name: "Acceptance", kind: "acceptance", ...assignments.acceptance });
  const rosters = steps.map(s => eligibleMembers(s, members, groups));
  const selfReviewOnly = rosters.slice(1).some(reviewers =>
    reviewers.length === 1 && rosters[0].some(a => a.user_id === reviewers[0].user_id),
  );
  const validSteps = rosters.every(row => row.length > 0) && !selfReviewOnly;
  function openBatch(id?: string) {
    setError(null);
    setBatchName("");
    setActiveBatch(id ?? null);
    setAssignments({ annotate: emptyAssignment(), review: emptyAssignment(), acceptance: emptyAssignment() });
    setBatchModal(true);
  }

  async function loadProjects() {
    setError(null);
    const pRes = await fetchWorkspaceProjects(workspaceId);
    if (pRes.ok) {
      setProjects(pRes.data);
      const urlProjectId = new URLSearchParams(window.location.search).get("projectId");
      if (urlProjectId && !selectedProject) {
        const match = pRes.data.find(p => p.id === urlProjectId);
        if (match) setSelectedProject(match);
      }
    } else setError(pRes.error?.message ?? "Failed to load projects");
  }

  async function loadProjectDetail() {
    const [mRes, gRes] = await Promise.all([fetchWorkflowOptionsApi(workspaceId), listWorkspaceGroups(workspaceId)]);
    if (mRes.ok) {
      setMembers(mRes.data.participants);
      setTemplates(mRes.data.templates);
      setBatchTemplateVer(mRes.data.templates[0]?.id ?? "");
    }
    if (gRes.ok) setGroups(gRes.data);
    if (!mRes.ok || !gRes.ok) setError(isZh ? "加载参与人员失败" : "Could not load participants");
  }

  useEffect(() => {
    void loadProjects();
  }, [workspaceId]);

  useEffect(() => {
    if (selectedProject) void loadProjectDetail();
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
    if (!selectedProject || saving || !validSteps) return;
    setSaving(true);
    const res = activeBatch
      ? await configureBatchStepsApi(workspaceId, activeBatch, steps)
      : await createBatchApi(workspaceId, selectedProject.id, {
          name: batchName.trim(), template_version_id: batchTemplateVer, steps,
        });
    setSaving(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to save batch");
      return;
    }
    setError(null);
    setBatchModal(false);
    setBatchName("");
    setDetailEpoch(e => e + 1);
  }

  // Full-Page Project Management Workspace (Overview / Tasks & Data / Metrics / Export / Step assignments)
  if (selectedProject) {
    return (
      <>
        {!batchModal && error && <p role="alert" className="text-xs text-red-600">{error}</p>}
        <span hidden id={"nav-target-"+selectedProject.id}/>
        <ProjectManagementDetailView
          key={`${selectedProject.id}-${detailEpoch}`}
          workspaceId={workspaceId}
          project={selectedProject}
          locale={locale}
          members={members}
          groups={groups}
          isWorkspaceAdmin={isWorkspaceAdmin}
          onBack={() => setSelectedProject(null)}
          onOpenNewBatch={() => openBatch()}
          onConfigureBatch={openBatch}
          onProjectUpdated={updated => {
            setSelectedProject(updated);
            setProjects(prev => prev.map(p => (p.id === updated.id ? updated : p)));
          }}
        />

        <ModalDialog
          open={batchModal}
          title={activeBatch ? (isZh ? "配置工作流" : "Configure workflow") : (isZh ? "新建标注批次" : "Create Annotation Batch")}
          onClose={() => setBatchModal(false)}
          footer={
            <>
              <Button variant="ghost" size="sm" onPress={() => setBatchModal(false)}>
                {isZh ? "取消" : "Cancel"}
              </Button>
              <Button
                variant="primary"
                size="sm"
                isDisabled={saving || !validSteps || (!activeBatch && (!batchName.trim() || !batchTemplateVer))}
                onPress={() => void handleCreateBatch()}
              >
                {activeBatch ? (isZh ? "保存" : "Save") : (isZh ? "创建批次" : "Create Batch")}
              </Button>
            </>
          }
        >
          <div className="space-y-3">
            {error && <p role="alert" className="text-xs text-red-600">{error}</p>}
            {!activeBatch && <>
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
                options={templates.map(t => ({ value: t.id, label: `${t.name} · v${t.version}` }))}
              />
            </div>
            </>}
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
              {isZh ? "包含验收步骤（Acceptance）" : "Include Acceptance step"}
            </label>
            <p className="text-xs text-cedar-muted">{isZh ? "每步至少分配一名有效成员。默认禁止自审，请为审核和验收安排其他人。" : "Assign at least one active person per step. Choose independent reviewers to avoid self-review."}</p>
            {selfReviewOnly && <p role="alert" className="text-xs text-amber-700">
              {isZh ? "部分标注只能由本人审核，请再添加一名审核或验收人员。" :
                "Some submissions would require self-review. Add another reviewer or approver."}
            </p>}
            {steps.map(s => (
              <StepParticipants key={s.kind} isZh={isZh} members={members} groups={groups}
                title={isZh ? { annotate: "标注", review: "审核", acceptance: "验收" }[s.kind] : s.name}
                value={assignments[s.kind]}
                onChange={next => setAssignments(prev => ({ ...prev, [s.kind]: next }))} />
            ))}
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
            <div className="text-xs text-cedar-muted">{p.description}</div>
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
              ? "点击项目或“进入管理”全页打开该项目，切换 Overview、Tasks & Data、Metrics、Export 与步骤分配。"
              : "Click a project or Manage to open its full-page workspace with Overview, Tasks & Data, Metrics, Export, and Step assignments."}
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
        navigatorView="projects"
        rows={projects}
        rowKey={p => p.id}
        columns={projectColumns}
        locale={locale}
        searchPlaceholder={isZh ? "搜索项目名称或编号..." : "Search project name or ID..."}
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
