import { useEffect, useState } from "react";
import {
  createWorkspaceTemplate,
  fetchWorkspaceTemplates,
  publishWorkspaceTemplateVersion,
  validateSampleOnServer,
} from "../../core/api/templates";
import { TEMPLATE_OWNERSHIPS, TEMPLATE_VERSION_STATUSES } from "../../core/enums";
import type { Locale } from "../../core/enums";
import type { TemplateItem, ValidationIssue } from "../../core/types/templates";
import { validateSampleClientSide } from "../../core/validation/templateValidator";

interface TemplatesViewProps {
  workspaceId: string;
  locale: Locale;
  onBack: () => void;
}

const copy = {
  en: {
    back: "← Back to Workspace",
    title: "Templates",
    newIntent: "+ New Intent Template Draft",
    systemTag: "Built-in",
    userTag: "Custom",
    publish: "Publish",
    published: "Published",
    draft: "Draft",
    sampleTitle: "Sample Validation Preview (UI vs API)",
    validateBtn: "Validate Sample",
    uiIssues: "UI Validator Paths",
    apiIssues: "API Validator Paths",
    validOk: "Valid (0 issues)",
    invalidJson: "Invalid JSON syntax",
  },
  "zh-CN": {
    back: "← 返回工作区",
    title: "标注模板",
    newIntent: "+ 新建意图分类模板草稿",
    systemTag: "系统内置",
    userTag: "自定义",
    publish: "发布冻结",
    published: "已发布",
    draft: "草稿",
    sampleTitle: "样本校验预览（UI 与 API 同路径对照）",
    validateBtn: "执行校验",
    uiIssues: "UI 校验字段路径",
    apiIssues: "API 校验字段路径",
    validOk: "校验通过（0 个错误）",
    invalidJson: "JSON 格式无效",
  },
} as const;

export function TemplatesView({ workspaceId, locale, onBack }: TemplatesViewProps) {
  const t = copy[locale];
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [sampleJson, setSampleJson] = useState('{\n  "input": {"text": ""},\n  "annotation": {"intent": "unknown"}\n}');
  const [uiIssues, setUiIssues] = useState<ValidationIssue[] | null>(null);
  const [apiIssues, setApiIssues] = useState<ValidationIssue[] | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  async function reload() {
    const res = await fetchWorkspaceTemplates(workspaceId);
    if (res.ok) {
      setTemplates(res.data);
      if (!selectedId && res.data.length > 0) {
        setSelectedId(res.data[0].id);
      }
    }
  }

  useEffect(() => {
    void reload();
  }, [workspaceId]);

  const selected = templates.find(item => item.id === selectedId) ?? templates[0] ?? null;
  const latestVersion = selected?.versions[selected.versions.length - 1] ?? null;

  async function handleCreateSampleTemplate() {
    setErrorMsg(null);
    const res = await createWorkspaceTemplate(workspaceId, {
      name: "Intent Classification",
      description: "Text intent labeling template",
      input_schema: {
        type: "object",
        required: ["text"],
        properties: { text: { type: "string", minLength: 1 } },
      },
      annotation_schema: {
        type: "object",
        required: ["intent"],
        properties: { intent: { type: "string", enum: ["billing", "support", "sales"] } },
      },
      ui_schema: {
        items: [
          { key: "text", component: "text", field: "input.text" },
          { key: "intent", component: "choice", field: "annotation.intent" },
        ],
      },
    });
    if (res.ok) {
      setSelectedId(res.data.id);
      await reload();
    } else {
      setErrorMsg(res.error?.message ?? "Failed to create template");
    }
  }

  async function handlePublish(templateId: string, versionId: string) {
    setErrorMsg(null);
    const res = await publishWorkspaceTemplateVersion(workspaceId, templateId, versionId);
    if (res.ok) {
      await reload();
    } else {
      setErrorMsg(res.error?.message ?? "Failed to publish version");
    }
  }

  async function handleValidateSample() {
    if (!selected || !latestVersion) return;
    setErrorMsg(null);
    let parsed: { input?: Record<string, unknown>; annotation?: Record<string, unknown> };
    try {
      parsed = JSON.parse(sampleJson) as {
        input?: Record<string, unknown>;
        annotation?: Record<string, unknown>;
      };
    } catch {
      setErrorMsg(t.invalidJson);
      return;
    }

    const inputObj = parsed.input ?? {};
    const localIssues = validateSampleClientSide(
      latestVersion.input_schema,
      latestVersion.annotation_schema,
      inputObj,
      parsed.annotation,
    );
    setUiIssues(localIssues);

    const serverRes = await validateSampleOnServer(
      workspaceId,
      selected.id,
      latestVersion.id,
      inputObj,
      parsed.annotation,
    );
    if (serverRes.ok) {
      setApiIssues(serverRes.data.issues);
    } else {
      setErrorMsg(serverRes.error?.message ?? "Validation request failed");
    }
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
        <button type="button" className="primary-btn" onClick={() => void handleCreateSampleTemplate()}>
          {t.newIntent}
        </button>
      </div>

      {errorMsg && <p role="alert" className="auth-error">{errorMsg}</p>}

      <div className="template-layout">
        <div className="template-list">
          {templates.map(item => {
            const ver = item.versions[item.versions.length - 1];
            const isSelected = selected?.id === item.id;
            return (
              <div
                key={item.id}
                className={`module-card template-item ${isSelected ? "selected" : ""}`}
                onClick={() => {
                  setSelectedId(item.id);
                  setUiIssues(null);
                  setApiIssues(null);
                }}
              >
                <div className="template-item-head">
                  <strong>{item.name}</strong>
                  <span className={`badge ${item.ownership === TEMPLATE_OWNERSHIPS.SYSTEM ? "accent" : "primary"}`}>
                    {item.ownership === TEMPLATE_OWNERSHIPS.SYSTEM ? t.systemTag : t.userTag}
                  </span>
                </div>
                <code>{item.id}</code>
                {ver && (
                  <div className="template-item-foot">
                    <span className="muted">
                      v{ver.version} · {ver.status === TEMPLATE_VERSION_STATUSES.PUBLISHED ? t.published : t.draft}
                    </span>
                    {ver.status === TEMPLATE_VERSION_STATUSES.DRAFT && (
                      <button
                        type="button"
                        className="ghost-btn"
                        onClick={event => {
                          event.stopPropagation();
                          void handlePublish(item.id, ver.id);
                        }}
                      >
                        {t.publish}
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {selected && latestVersion && (
          <div className="auth-card">
            <h3>{t.sampleTitle}</h3>
            <p className="muted">
              {selected.name} · v{latestVersion.version} ({latestVersion.renderer_key})
            </p>
            <textarea
              className="json-input"
              rows={6}
              value={sampleJson}
              onChange={event => setSampleJson(event.target.value)}
            />
            <button type="button" className="primary-btn" onClick={() => void handleValidateSample()}>
              {t.validateBtn}
            </button>

            {uiIssues !== null && (
              <div className="validation-grid">
                <div>
                  <strong>{t.uiIssues}</strong>
                  {uiIssues.length === 0 ? (
                    <p className="online">{t.validOk}</p>
                  ) : (
                    <ul>
                      {uiIssues.map((issue, idx) => (
                        <li key={idx}>
                          <code>{issue.path}</code> ({issue.code})
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div>
                  <strong>{t.apiIssues}</strong>
                  {apiIssues && apiIssues.length === 0 ? (
                    <p className="online">{t.validOk}</p>
                  ) : (
                    <ul>
                      {(apiIssues ?? []).map((issue, idx) => (
                        <li key={idx}>
                          <code>{issue.path}</code> ({issue.code})
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
