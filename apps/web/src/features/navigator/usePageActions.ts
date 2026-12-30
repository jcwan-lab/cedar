import { useEffect, useMemo, useState } from "react";
import type { NavigatorPage, QuickActions, EvaluationSelection } from "../../core/types/navigator";
import type { Destination } from "../../core/enums/navigator";
import type { Locale } from "../../core/enums";
import type { navigatorClient } from "../../core/api/navigator";
import { usePageLayerValue } from "./PageState";

export function usePageActions(
  request: ReturnType<typeof navigatorClient>,
  open: boolean,
  page: Destination | null,
  locale: Locale,
  attach: boolean,
  selection: EvaluationSelection | null,
  version: string | null,
  job: string | null | undefined,
) {
  const layer = usePageLayerValue();
  const [refresh, reload] = useState(0);
  function refreshActions() {
    setActions(undefined);
    reload((n) => n + 1);
  }
  const [actions, setActions] = useState<QuickActions>();
  const snapshot = useMemo<NavigatorPage | null>(() => {
    const revision = crypto.randomUUID();
    if (job !== undefined)
      return {
        page: "jobs",
        schema_version: 2,
        revision,
        focus: attach ? (job ? { view: "job", object_id: job } : { view: "timeline" }) : undefined,
      };
    if (!page || layer?.focus.view === "job") return null;
    return {
      page,
      revision,
      schema_version: 2,
      focus: attach ? layer?.focus : undefined,
      ...(attach &&
      selection &&
      page === "evaluations" &&
      (!layer || ["pipeline", "outputs", "snapshot"].includes(layer.focus.view))
        ? selection
        : {}),
      ...(attach && version && page === "datasets" && layer?.focus.view === "dataset"
        ? { version_id: version }
        : {}),
    };
  }, [page, locale, layer, attach, selection?.task_id, selection?.attempt_id, version, job]);
  useEffect(() => {
    setActions(undefined);
    if (!open || !snapshot) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      request<QuickActions>(
        "capabilities/resolve",
        "POST",
        { page: snapshot, language: locale },
        controller.signal,
      )
        .then((data) => {
          if (!controller.signal.aborted) setActions(data);
        })
        .catch(() => {
          /* Free text remains usable. */
        });
    }, 100);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [request, open, snapshot, locale, refresh]);
  return {
    snapshot,
    layer,
    refreshActions,
    moreActions: actions && actions.revision === snapshot?.revision ? (actions.more_actions ?? []) : [],
    actions: actions && actions.revision === snapshot?.revision ? actions.quick_actions : [],
  };
}
