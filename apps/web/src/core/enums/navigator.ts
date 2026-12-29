export const NAV_DESTINATIONS = [
  "tasks",
  "projects",
  "templates",
  "datasets",
  "exports",
  "runners",
  "evaluations",
  "jobs",
  "acl",
] as const;
export type Destination = (typeof NAV_DESTINATIONS)[number];

export const NAV_RUN_STATES = [
  "pending",
  "running",
  "completed",
  "cancelled",
  "failed",
  "timed_out",
] as const;
export type RunState = (typeof NAV_RUN_STATES)[number];

export const NAV_PREFERENCES = ["note", "language", "format", "metric", "domain", "navigation"] as const;
export type Preference = (typeof NAV_PREFERENCES)[number];

export const NAV_FEEDBACK = ["helpful", "unhelpful", "wrong_target"] as const;
export type Feedback = (typeof NAV_FEEDBACK)[number];
