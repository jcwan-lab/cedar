export const DATASET_PURPOSES = {
  TRAIN: "train",
  TEST: "test",
} as const;

export type DatasetPurpose = (typeof DATASET_PURPOSES)[keyof typeof DATASET_PURPOSES];

export const EXPORT_FORMATS = {
  JSONL: "jsonl",
  CSV: "csv",
  CEDAR_EXCHANGE_V1: "cedar_exchange_v1",
} as const;

export type ExportFormat = (typeof EXPORT_FORMATS)[keyof typeof EXPORT_FORMATS];

export const EXPORT_STATUSES = {
  PENDING: "pending",
  RUNNING: "running",
  READY: "ready",
  FAILED: "failed",
} as const;

export type ExportStatus = (typeof EXPORT_STATUSES)[keyof typeof EXPORT_STATUSES];

export const PROJECT_EXPORT_MODES = {
  DOWNLOAD: "download",
  MIGRATE: "migrate",
} as const;

export type ProjectExportMode =
  (typeof PROJECT_EXPORT_MODES)[keyof typeof PROJECT_EXPORT_MODES];

export const DATASET_ERROR_CODES = {
  FOLDER_NOT_FOUND: "datasets.folder_not_found",
  FOLDER_CYCLE: "datasets.folder_cycle",
  DATASET_NOT_FOUND: "datasets.not_found",
  VERSION_NOT_FOUND: "datasets.version_not_found",
  TEMPLATE_MISMATCH: "datasets.template_mismatch",
  NOT_ACCEPTED: "datasets.not_accepted",
  SPLIT_OVERLAP: "datasets.split_overlap",
  MEMBER_NOT_FOUND: "datasets.member_not_found",
  DUPLICATE_SAMPLE_KEY: "datasets.duplicate_sample_key",
  EMPTY_MEMBERS: "datasets.empty_members",
  EXPORT_NOT_FOUND: "datasets.export_not_found",
  IMPORT_MAPPING_INVALID: "datasets.import_mapping_invalid",
} as const;

export type DatasetErrorCode =
  (typeof DATASET_ERROR_CODES)[keyof typeof DATASET_ERROR_CODES];
