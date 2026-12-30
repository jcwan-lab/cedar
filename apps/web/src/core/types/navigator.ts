import type { Destination, Feedback, Preference, RunState } from "../enums/navigator";

export interface Feature {
  id: string;
  title: string;
  guide: string;
  destination: Destination;
  source: string;
  related: string[];
}

export type Operation =
  | "configure_batch_steps"
  | "update_batch_step"
  | "import_batch_samples"
  | "import_preannotations"
  | "import_dialogue_package"
  | "assign_attempt"
  | "cancel_work_item"
  | "create_project_export"
  | "migrate_project_data"
  | "claim_task"
  | "open_reserved"
  | "release_claims"
  | "save_attempt_draft"
  | "skip_attempt"
  | "create_template"
  | "create_template_version"
  | "update_template_version"
  | "create_folder"
  | "update_folder"
  | "move_folder"
  | "update_dataset"
  | "derive_dataset_draft"
  | "review_dataset_draft"
  | "save_item_draft"
  | "create_export"
  | "create_runner_version"
  | "update_runner_version"
  | "create_model_version"
  | "publish_template"
  | "publish_runner"
  | "freeze_dataset"
  | "submit_annotation"
  | "submit_review"
  | "trigger_evaluation"
  | "rerun_evaluation"
  | "cancel_evaluation"
  | "retry_node"
  | "create_batch"
  | "update_project"
  | "update_runner"
  | "create_runner"
  | "create_model"
  | "create_project"
  | "create_dataset"
  | "create_evaluation_run";
export type Draft = {
  tool: Operation;
  target_id?: string;
  params?: Record<string, unknown>;
  node?: string;
  decision?: "approve" | "return";
  reason?: string;
  purpose?: "train" | "test";
  name?: string;
  description?: string;
  project_id?: string;
  runner_id?: string;
  template_version_id?: string;
  folder_id?: string;
  template_id?: string | null;
  language?: string;
  dataset_version_id?: string;
  model_version_id?: string;
  runner_version_id?: string;
  inputs?: Record<string, unknown>;
};
export interface Capabilities {
  operations: Operation[];
  suggestions: Feature[];
  preferences: Record<Preference, string[]>;
  topics: Record<string, string>;
  model_enabled: boolean;
  requires_external_consent?: boolean;
  memory_enabled: boolean;
}

export interface Conversation {
  id: string;
  title: string;
  version: number;
  updated_at: string;
  active_request: string | null;
}

export interface EvaluationSelection {
  task_id: string;
  attempt_id: string | null;
}

type PublicInputs = { batch_size: number | null; concurrency: number | null };

export interface EvaluationRef extends EvaluationSelection {
  display_id: number | null;
  attempt_number: number | null;
  status: string;
  model: string | null;
  runner: string | null;
  submitted: PublicInputs | null;
  observed: PublicInputs | null;
  inputs_observed_at: string | null;
  observed_at: string;
  dataset_version_id: string | null;
  dataset_version: number | null;
}

export interface Message {
  id: string;
  language?: "en" | "zh-CN" | null;
  request_id: string;
  role: "user" | "assistant";
  sequence: number;
  text: string;
  evidence: {
    export_panel?: "dataset" | "project" | null;
    page?: Partial<NavigatorPage> | null;
    action_id: string | null;
    remaining: Operation[];
    operation: Operation | null;
    memory_proposal: { quote: string; topic: string } | null;
    memory_action: "propose_memory" | "forget_memory" | null;
    resources: Resource[];
    pending: string | null;
    more: boolean;
    concise: boolean;
    generated: boolean;
    compacted: boolean;
    features: Feature[];
    evaluations: EvaluationRef[];
    ordered: boolean;
    memory_ids: string[];
  };
}

export interface Run {
  id: string;
  request_id: string;
  state: RunState;
  stage: string;
  fallback: string | null;
  version: number;
  answer: Message | null;
  feedback: Feedback | null;
}

export interface Memory {
  importance: number | null;
  source_id: string | null;
  topic: string;
  id: string;
  key: Preference;
  value: string;
  version: number;
  enabled: boolean;
  expires_at: string | null;
  updated_at: string;
}

export interface Resource {
  display_id: number | null;
  dataset_display_id: number | null;
  kind: "project" | "assignment" | "task" | "version" | "dataset" | "job";
  id: string;
  label: string;
  detail: string;
  observed_at: string;
}

export type Action =
  | { destination: "runners"; kind: "registry"; id: string; tab: "models" | "runners" }
  | { destination: "projects" | "tasks"; kind: "project"; id: string }
  | { destination: "tasks"; kind: "task"; id: string }
  | { destination: "datasets"; kind: "dataset"; id: string }
  | { destination: "jobs"; kind: "job"; id: string }
  | { destination: Destination; kind: "feature" }
  | { destination: "evaluations"; kind: "report" | "snapshot"; task: string; attempt: string }
  | { destination: "datasets"; kind: "version"; version: string };

export type NavigatorWindow = {
  bound?: boolean;
  query: string;
  number: number;
  size: number;
  rows: string[];
};
export type NavigatorFocus =
  | { view: "template_designer"; template_id?: string; version_id?: string }
  | { view: "matrix" | "groups"; window?: NavigatorWindow }
  | { view: "projects" | "templates" | "runs"; window: NavigatorWindow; attempts?: (string | null)[] }
  | { view: "pipeline"; node?: string; node_attempt_id?: string }
  | { view: "outputs"; samples?: NavigatorWindow }
  | { view: "compare"; pair: { task_id: string; attempt_id: string }[]; sample_id?: string }
  | {
      view: "evaluation_form";
      dataset_version_id?: string;
      model_version_id?: string;
      runner_version_id?: string;
    }
  | {
      view: "runners" | "models";
      window: NavigatorWindow;
    }
  | {
      view: "project";
      project_id: string;
      tab: "overview" | "details" | "metrics" | "members" | "export";
      batch_id?: string;
      step_id?: string;
      user_id?: string;
      query?: string;
      status?: string;
      mode?: "tasks" | "data";
      annotation_id?: string;
      source_id?: string;
    }
  | { view: "exports"; folder_id?: string; window?: NavigatorWindow }
  | { view: "dataset"; object_id: string; source_item_id?: string }
  | { view: "dag"; object_id: string; runner_version_id?: string }
  | { view: "folder" | "job" | "annotation"; object_id: string }
  | {
      view: "template";
      object_id: string;
      template_version_id?: string;
      template_tab?: "versions" | "schema" | "validate";
    }
  | {
      view: "task_queues" | "dataset_folders" | "timeline" | "snapshot" | "folders";
    };

export interface NavigatorPage {
  page: Destination;
  schema_version: 2;
  revision: string;
  focus?: NavigatorFocus;
  task_id?: string;
  attempt_id?: string | null;
  version_id?: string;
}
export interface QuickAction {
  key: string;
  label: string;
  kind: "read" | "prepare" | "guide";
}
export interface QuickActions {
  revision: string;
  quick_actions: QuickAction[];
  more_actions?: QuickAction[];
}
