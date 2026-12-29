import type { Destination, Feedback, Preference, RunState } from "../enums/navigator";

export interface Feature {
  id: string;
  title: string;
  guide: string;
  destination: Destination;
  source: string;
  related: string[];
}

export type Operation = "create_project" | "create_dataset" | "create_evaluation_run";
export type Draft = {
  tool: Operation;
  name?: string;
  description?: string;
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
  request_id: string;
  role: "user" | "assistant";
  sequence: number;
  text: string;
  evidence: {
    action_id: string | null;
    remaining: Operation[];
    operation: Operation | null;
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
  kind: "project" | "assignment" | "task" | "version" | "dataset" | "job";
  id: string;
  label: string;
  detail: string;
  observed_at: string;
}

export type Action =
  | { destination: "projects" | "tasks"; kind: "project"; id: string }
  | { destination: "tasks"; kind: "task"; id: string }
  | { destination: "datasets"; kind: "dataset"; id: string }
  | { destination: "jobs"; kind: "job"; id: string }
  | { destination: Destination; kind: "feature" }
  | { destination: "evaluations"; kind: "report" | "snapshot"; task: string; attempt: string }
  | { destination: "datasets"; kind: "version"; version: string };
