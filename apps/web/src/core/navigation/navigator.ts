import type { Action } from "../types/navigator";
import { NAV_DESTINATIONS } from "../enums/navigator";

const uuid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;

export function navigationQuery(action: Action): string | null {
  if (!NAV_DESTINATIONS.includes(action.destination)) return null;
  switch (action.kind) {
    case "registry":
      return uuid.test(action.id) && ["models", "runners"].includes(action.tab)
        ? "?" + new URLSearchParams({ tab: action.tab, registryId: action.id })
        : null;
    case "feature":
      return "";
    case "task":
    case "project":
    case "dataset":
    case "job":
      if (!uuid.test(action.id)) return null;
      return "?" + new URLSearchParams({ [action.kind + "Id"]: action.id });
    case "snapshot":
    case "report":
      if (!uuid.test(action.task) || !uuid.test(action.attempt)) return null;
      return (
        "?" +
        new URLSearchParams({
          runId: action.task,
          attemptId: action.attempt,
          tab: action.kind === "report" ? "outputs" : "snapshot",
        })
      );
    case "version":
      if (!uuid.test(action.version)) return null;
      return "?" + new URLSearchParams({ versionId: action.version });
    default:
      return null;
  }
}
