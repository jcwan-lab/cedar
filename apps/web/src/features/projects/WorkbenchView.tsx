import { useEffect, useState } from "react";
import {
  claimNextAttempt,
  fetchBatchSteps,
  fetchProjectBatches,
  fetchWorkspaceProjects,
  openReserved,
  releaseRemainingClaims,
  saveAttemptDraftApi,
  submitAnnotationApi,
  submitReviewApi,
} from "../../core/api/workflow";
import { STEP_ATTEMPT_STATUSES, STEP_KINDS, type Locale } from "../../core/enums";
import type { DialogueGraph } from "../../core/types/dialogue";
import type {
  BatchStep,
  BatchSummary,
  ProjectSummary,
  StepAttempt,
} from "../../core/types/workflow";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";

interface WorkbenchViewProps {
  workspaceId: string;
  locale: Locale;
  onBack: () => void;
}

const copy = {
  en: {
    back: "← Back to Workspace",
    title: "Focus Annotation Workbench",
    project: "Project",
    batch: "Batch",
    step: "Step",
    claimNext: "Claim Next",
    release: "Pause & Release",
    saveDraft: "Save Draft",
    submit: "Submit",
    approve: "Approve",
    returnItem: "Return for Rework",
    returnReasonPlaceholder: "Describe why this submission needs rework…",
    emptyQueue: "No claimable items in this step right now.",
    draftSaved: "Draft saved",
    reworkBanner: "Returned for rework",
    inputTitle: "Sample Input",
    annotationTitle: "Annotation Payload (JSON)",
    submittedReview: "Submitted Revision to Review",
    invalidJson: "Annotation payload must be valid JSON object.",
    openReservedBtn: "Open Reserved Item",
  },
  "zh-CN": {
    back: "← 返回工作区",
    title: "专注标注工作台（Focus）",
    project: "项目",
    batch: "批次",
    step: "步骤",
    claimNext: "领取下一条",
    release: "暂停并交还",
    saveDraft: "保存草稿",
    submit: "提交标注",
    approve: "审核通过",
    returnItem: "退回返工",
    returnReasonPlaceholder: "填写退回原因，帮助标注员修正…",
    emptyQueue: "当前步骤暂无可领取的任务。",
    draftSaved: "草稿已保存",
    reworkBanner: "退回返工意见",
    inputTitle: "样本输入",
    annotationTitle: "标注内容（JSON）",
    submittedReview: "待审核的标注修订",
    invalidJson: "标注内容必须是合法的 JSON 对象。",
    openReservedBtn: "打开预留样本",
  },
} as const;

export function WorkbenchView({ workspaceId, locale, onBack }: WorkbenchViewProps) {
  const t = copy[locale];
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState("");
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [batchId, setBatchId] = useState("");
  const [steps, setSteps] = useState<BatchStep[]>([]);
  const [stepId, setStepId] = useState("");

  const [queueAttempts, setQueueAttempts] = useState<StepAttempt[]>([]);
  const [activeAttempt, setActiveAttempt] = useState<StepAttempt | null>(null);
  const [draftVersion, setDraftVersion] = useState(0);
  const [payloadText, setPayloadText] = useState("{}");
  const [returnReason, setReturnReason] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      const res = await fetchWorkspaceProjects(workspaceId);
      if (res.ok) {
        setProjects(res.data);
        if (res.data.length > 0) setProjectId(res.data[0].id);
      }
    })();
  }, [workspaceId]);

  useEffect(() => {
    if (!projectId) {
      setBatches([]);
      setBatchId("");
      return;
    }
    void (async () => {
      const res = await fetchProjectBatches(workspaceId, projectId);
      if (res.ok) {
        setBatches(res.data);
        setBatchId(res.data[0]?.id ?? "");
      }
    })();
  }, [workspaceId, projectId]);

  useEffect(() => {
    if (!batchId) {
      setSteps([]);
      setStepId("");
      return;
    }
    void (async () => {
      const res = await fetchBatchSteps(workspaceId, batchId);
      if (res.ok) {
        setSteps(res.data);
        setStepId(res.data[0]?.id ?? "");
      }
    })();
  }, [workspaceId, batchId]);

  function activateAttempt(attempt: StepAttempt) {
    setActiveAttempt(attempt);
    const base = attempt.draft?.payload ?? attempt.input_revision_payload ?? {};
    setDraftVersion(attempt.draft?.version ?? 0);
    setPayloadText(JSON.stringify(base, null, 2));
    setReturnReason("");
  }

  async function handleClaimNext() {
    if (!batchId || !stepId) return;
    setErrorMsg(null);
    setStatusMsg(null);
    const res = await claimNextAttempt(workspaceId, batchId, stepId, `web-${Date.now()}`);
    if (!res.ok) {
      setErrorMsg(res.error?.message ?? "Claim failed");
      return;
    }
    if (res.status === 204 || !res.data || res.data.attempts.length === 0) {
      setActiveAttempt(null);
      setQueueAttempts([]);
      setStatusMsg(t.emptyQueue);
      return;
    }
    setQueueAttempts(res.data.attempts);
    const first = res.data.attempts[0];
    if (first.status === STEP_ATTEMPT_STATUSES.IN_PROGRESS) {
      activateAttempt(first);
    } else {
      setActiveAttempt(null);
    }
  }

  async function handleOpenReserved(attemptId: string) {
    setErrorMsg(null);
    const res = await openReserved(workspaceId, batchId, attemptId);
    if (res.ok) {
      activateAttempt(res.data);
    } else {
      setErrorMsg(res.error?.message ?? "Could not open reserved item");
    }
  }

  async function handleSaveDraft() {
    if (!activeAttempt) return;
    setErrorMsg(null);
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(payloadText) as Record<string, unknown>;
    } catch {
      setErrorMsg(t.invalidJson);
      return;
    }
    const res = await saveAttemptDraftApi(
      workspaceId,
      activeAttempt.id,
      parsed,
      draftVersion,
      activeAttempt.lease_generation,
      `draft-${Date.now()}`,
    );
    if (res.ok) {
      setDraftVersion(res.data.version);
      setStatusMsg(`${t.draftSaved} (v${res.data.version})`);
    } else {
      setErrorMsg(res.error?.message ?? "Failed to save draft");
    }
  }

  async function handleSubmitAnnotation() {
    if (!activeAttempt) return;
    setErrorMsg(null);
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(payloadText) as Record<string, unknown>;
    } catch {
      setErrorMsg(t.invalidJson);
      return;
    }
    const res = await submitAnnotationApi(
      workspaceId,
      activeAttempt.id,
      parsed,
      activeAttempt.lease_generation,
      draftVersion > 0 ? draftVersion : null,
      `sub-${Date.now()}`,
    );
    if (res.ok) {
      setActiveAttempt(null);
      await handleClaimNext();
    } else {
      setErrorMsg(res.error?.message ?? "Submission failed");
    }
  }

  async function handleReview(approved: boolean) {
    if (!activeAttempt) return;
    setErrorMsg(null);
    const res = await submitReviewApi(
      workspaceId,
      activeAttempt.id,
      approved,
      activeAttempt.lease_generation,
      `rev-${Date.now()}`,
      approved ? undefined : returnReason,
    );
    if (res.ok) {
      setActiveAttempt(null);
      await handleClaimNext();
    } else {
      setErrorMsg(res.error?.message ?? "Review failed");
    }
  }

  async function handleRelease() {
    if (!batchId || !stepId) return;
    setErrorMsg(null);
    await releaseRemainingClaims(workspaceId, batchId, stepId);
    setActiveAttempt(null);
    setQueueAttempts([]);
  }

  let parsedDialogueGraph: DialogueGraph | null = null;
  try {
    const obj = JSON.parse(payloadText) as { graph?: DialogueGraph };
    if (obj && obj.graph && Array.isArray(obj.graph.nodes) && Array.isArray(obj.graph.edges)) {
      parsedDialogueGraph = obj.graph;
    }
  } catch {
    parsedDialogueGraph = null;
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
        <div className="header-actions">
          <label>
            {t.project}
            <select value={projectId} onChange={e => setProjectId(e.target.value)}>
              {projects.map(p => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t.batch}
            <select value={batchId} onChange={e => setBatchId(e.target.value)}>
              {batches.map(b => (
                <option key={b.id} value={b.id}>{b.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t.step}
            <select value={stepId} onChange={e => setStepId(e.target.value)}>
              {steps.map(s => (
                <option key={s.id} value={s.id}>{s.step_order}. {s.name} ({s.kind})</option>
              ))}
            </select>
          </label>
          <button type="button" className="primary-btn" onClick={() => void handleClaimNext()}>
            {t.claimNext}
          </button>
          {(activeAttempt || queueAttempts.length > 0) && (
            <button type="button" className="ghost-btn" onClick={() => void handleRelease()}>
              {t.release}
            </button>
          )}
        </div>
      </div>

      {errorMsg && <p role="alert" className="auth-error">{errorMsg}</p>}
      {statusMsg && <p role="status" className="online">{statusMsg}</p>}

      {!activeAttempt && queueAttempts.length > 0 && (
        <div className="module-grid">
          {queueAttempts.map(item => (
            <div key={item.id} className="module-card">
              <strong>{item.stable_sample_key}</strong>
              <span className="muted">round #{item.round} · {item.status}</span>
              <button
                type="button"
                className="primary-btn"
                onClick={() => void handleOpenReserved(item.id)}
              >
                {t.openReservedBtn}
              </button>
            </div>
          ))}
        </div>
      )}

      {activeAttempt && (
        <article className="auth-card focus-card">
          <div className="template-item-head">
            <strong>{activeAttempt.stable_sample_key}</strong>
            <span className="badge primary">
              {activeAttempt.step_kind} · round #{activeAttempt.round} · gen {activeAttempt.lease_generation}
            </span>
          </div>

          {activeAttempt.return_reason && (
            <div className="rework-banner">
              <strong>{t.reworkBanner}:</strong> {activeAttempt.return_reason}
            </div>
          )}

          <div>
            <h3>{t.inputTitle}</h3>
            <pre className="command"><code>{JSON.stringify(activeAttempt.input_payload, null, 2)}</code></pre>
          </div>

          {activeAttempt.step_kind === STEP_KINDS.ANNOTATE ? (
            <>
              {parsedDialogueGraph ? (
                <DialogueGraphEditor
                  graph={parsedDialogueGraph}
                  locale={locale}
                  onChange={nextGraph => setPayloadText(JSON.stringify({ graph: nextGraph }, null, 2))}
                />
              ) : (
                <label className="field">
                  <span>{t.annotationTitle}</span>
                  <textarea
                    className="json-input"
                    rows={6}
                    value={payloadText}
                    onChange={e => setPayloadText(e.target.value)}
                  />
                </label>
              )}
              <div className="header-actions">
                <button type="button" className="ghost-btn" onClick={() => void handleSaveDraft()}>
                  {t.saveDraft}
                </button>
                <button type="button" className="primary-btn" onClick={() => void handleSubmitAnnotation()}>
                  {t.submit}
                </button>
              </div>
            </>
          ) : (
            <>
              <div>
                <h3>{t.submittedReview}</h3>
                <pre className="command">
                  <code>{JSON.stringify(activeAttempt.input_revision_payload ?? {}, null, 2)}</code>
                </pre>
              </div>
              <label className="field">
                <input
                  type="text"
                  placeholder={t.returnReasonPlaceholder}
                  value={returnReason}
                  onChange={e => setReturnReason(e.target.value)}
                />
              </label>
              <div className="header-actions">
                <button type="button" className="primary-btn" onClick={() => void handleReview(true)}>
                  {t.approve}
                </button>
                <button type="button" className="ghost-btn" onClick={() => void handleReview(false)}>
                  {t.returnItem}
                </button>
              </div>
            </>
          )}
        </article>
      )}
    </section>
  );
}
