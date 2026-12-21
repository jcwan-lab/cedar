export const WORKFLOW_TASK_TYPES = {
  EVALUATION: "evaluation",
  GENERAL: "general",
} as const;

export type WorkflowTaskType = (typeof WORKFLOW_TASK_TYPES)[keyof typeof WORKFLOW_TASK_TYPES];
