import type { BackgroundJobStatus, JobEventLevel } from "../enums";

export interface BackgroundJobEvent {
  id: string;
  job_id: string;
  seq: number;
  level: JobEventLevel;
  stage: string;
  message: string;
  progress_percent: number | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface BackgroundJob {
  display_id: number;
  id: string;
  scope_key: string;
  task_name: string;
  idempotency_key: string;
  subject_type: string;
  subject_id: string;
  actor_user_id: string | null;
  actor_username: string | null;
  title: string;
  status: BackgroundJobStatus;
  progress_percent: number;
  progress_message: string;
  result_summary: Record<string, unknown>;
  attempt_count: number;
  max_attempts: number;
  next_retry_at: string | null;
  lease_until: string | null;
  last_message_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  last_error_code: string | null;
  last_error_summary: string | null;
  created_at: string;
  updated_at: string;
  events: BackgroundJobEvent[];
}

export interface JobsWsMessage {
  type: "jobs_snapshot";
  jobs: BackgroundJob[];
}
