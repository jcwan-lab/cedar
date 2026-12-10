import { useState } from "react";
import type { AppMessages } from "../../core/i18n/messages";
import type { AuthSessionResponse } from "../../core/types/access";
import { MODULE_KEYS, type Locale, type ModuleKey } from "../../core/enums";
import { DatasetsView } from "../datasets/DatasetsView";
import { EvaluationsView } from "../evaluations/EvaluationsView";
import { WorkbenchView } from "../projects/WorkbenchView";
import { TemplatesView } from "../templates/TemplatesView";

interface WorkspaceShellProps {
  session: AuthSessionResponse;
  locale: Locale;
  text: AppMessages;
  onSwitchWorkspace: (workspaceId: string) => void;
}

export function WorkspaceShell({
  session,
  locale,
  text,
  onSwitchWorkspace,
}: WorkspaceShellProps) {
  const [activeModule, setActiveModule] = useState<ModuleKey | null>(null);
  const activeWorkspace =
    session.workspaces.find(ws => ws.id === session.active_workspace_id) ?? null;

  if (activeWorkspace && activeModule === "templates" && activeWorkspace.modules.includes("templates")) {
    return (
      <TemplatesView
        workspaceId={activeWorkspace.id}
        locale={locale}
        onBack={() => setActiveModule(null)}
      />
    );
  }

  if (activeWorkspace && activeModule === "projects" && activeWorkspace.modules.includes("projects")) {
    return (
      <WorkbenchView
        workspaceId={activeWorkspace.id}
        locale={locale}
        onBack={() => setActiveModule(null)}
      />
    );
  }

  if (activeWorkspace && activeModule === "datasets" && activeWorkspace.modules.includes("datasets")) {
    return (
      <DatasetsView
        workspaceId={activeWorkspace.id}
        locale={locale}
        onBack={() => setActiveModule(null)}
      />
    );
  }

  if (activeWorkspace && activeModule === "evaluations" && activeWorkspace.modules.includes("evaluations")) {
    return (
      <EvaluationsView
        workspaceId={activeWorkspace.id}
        locale={locale}
        onBack={() => setActiveModule(null)}
      />
    );
  }

  return (
    <section className="workspace-shell">
      <div className="workspace-bar">
        <div>
          <h2>{session.user.username}</h2>
          <div className="badges">
            {session.user.is_platform_admin && <span className="badge accent">{text.platformAdmin}</span>}
            {activeWorkspace?.is_workspace_admin && <span className="badge primary">{text.workspaceAdmin}</span>}
          </div>
        </div>
        <label className="workspace-picker">
          {text.workspace}
          {session.workspaces.length > 0 ? (
            <select
              value={session.active_workspace_id ?? ""}
              onChange={event => {
                setActiveModule(null);
                onSwitchWorkspace(event.target.value);
              }}
            >
              {session.workspaces.map(ws => (
                <option key={ws.id} value={ws.id}>
                  {ws.name} ({ws.slug})
                </option>
              ))}
            </select>
          ) : (
            <span className="muted">{text.noWorkspace}</span>
          )}
        </label>
      </div>

      {activeWorkspace && (
        <div className="module-panel">
          <h3>{text.enabledModules}</h3>
          {activeWorkspace.modules.length === 0 ? (
            <p className="muted">{text.noModules}</p>
          ) : (
            <div className="module-grid">
              {MODULE_KEYS.filter(mod => activeWorkspace.modules.includes(mod)).map(mod => (
                <button
                  key={mod}
                  type="button"
                  className="module-card module-btn"
                  onClick={() => setActiveModule(mod)}
                >
                  <strong>{text.moduleLabels[mod]}</strong>
                  <code>{mod}</code>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
