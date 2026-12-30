import type {
  EvaluationRunStatus,
  MetricDirection,
  ModelSourceType,
  RunnerVersionStatus,
  WORKFLOW_TASK_TYPES,
} from "../enums";

export interface RunnerVersionSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  runner_id: string;
  version: number;
  status: RunnerVersionStatus;
  template_id: string;
  bound_model_id?: string | null;
  compatible_template_versions: number[];
  namespace: string;
  workflow_template_name: string;
  workflow_template_spec?: Record<string, unknown>;
  spec_digest: string;
  dependency_digests: Record<string, string>;
  image_digests: string[];
  resource_preset: Record<string, unknown>;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  published_at: string | null;
  created_at: string;
}

export interface RunnerSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  versions: RunnerVersionSummary[];
  created_at: string;
}

export interface ModelVersionSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  model_id: string;
  version_label: string;
  source_type: ModelSourceType;
  image_digest: string | null;
  endpoint_url: string | null;
  endpoint_version: string | null;
  reproducibility_note: string;
  created_at: string;
}

export interface ModelSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  versions: ModelVersionSummary[];
  created_at: string;
}

export interface EvaluationAlert {
  code: string;
  sample_key: string | null;
  params: Record<string, unknown>;
  message: string;
}

export interface EvaluationMetric {
  metric_key: string;
  value: number;
  unit: string;
  direction: MetricDirection;
  valid_sample_count: number;
  calculator_version: string;
}

export interface EvaluationPrediction {
  display_id: number;
  source_item_id: string;
  stable_sample_key: string;
  accepted_revision_id: string;
  reference_payload: Record<string, unknown>;
  prediction_payload: Record<string, unknown>;
  sample_metrics: Record<string, unknown>;
  is_empty_prediction: boolean;
}

export interface EvaluationAttempt {
  id: string;
  run_id: string;
  attempt_number: number;
  status: EvaluationRunStatus;
  argo_namespace: string;
  argo_workflow_name: string;
  argo_workflow_uid: string | null;
  argo_phase: string | null;
  outputs_manifest_digest: string | null;
  alerts: EvaluationAlert[];
  node_diagnostics: Array<Record<string, unknown>>;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface EvaluationRunSummary {
  display_id: number;
  type: typeof WORKFLOW_TASK_TYPES.EVALUATION;
  id: string;
  workspace_id: string;
  dataset_version_id: string;
  model_version_id: string;
  runner_version_id: string;
  status: EvaluationRunStatus;
  inputs: Record<string, unknown>;
  request_snapshot: Record<string, unknown>;
  latest_attempt: EvaluationAttempt | null;
  attempts: EvaluationAttempt[];
  created_at: string;
  updated_at: string;
}

export interface EvaluationReport {
  run: EvaluationRunSummary;
  attempt: EvaluationAttempt;
  metrics: EvaluationMetric[];
  predictions: EvaluationPrediction[];
  metrics_download_url: string | null;
  predictions_download_url: string | null;
}

export interface EvaluationCompareResult {
  comparable: boolean;
  differences: string[];
  changed_inputs: string[];
  left: EvaluationReport;
  right: EvaluationReport;
}

export interface ArgoPipelineNode {
  id: string;
  name: string;
  phase: string;
  dependencies: string[];
  message: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ArgoPipelineSnapshot {
  type: "pipeline_snapshot" | "pipeline_complete" | "access_revoked";
  run_id: string;
  attempt_id: string;
  attempt_number: number;
  status: EvaluationRunStatus;
  dataset_name: string;
  dataset_version_label: string;
  manifest_digest: string;
  model_label: string;
  runner_label: string;
  argo_namespace: string;
  argo_workflow_name: string;
  argo_workflow_uid: string | null;
  argo_phase: string | null;
  is_terminal: boolean;
  nodes: ArgoPipelineNode[];
  alerts: EvaluationAlert[];
  updated_at: string;
}

export interface ArgoWorkflowYaml {
  run_id: string;
  attempt_id: string;
  attempt_number: number;
  workflow_name: string;
  namespace: string;
  runner_label: string;
  spec_digest: string;
  yaml: string;
}

export interface ArgoNodeLogs {
  run_id: string;
  attempt_id: string;
  node_id: string;
  node_name: string;
  pod_name: string;
  container_name: string;
  phase: string;
  image: string | null;
  command: string[];
  message: string;
  started_at: string | null;
  finished_at: string | null;
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown>;
  node_yaml: string;
  logs: string[];
}
