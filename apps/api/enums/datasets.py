from enum import StrEnum


class DatasetPurpose(StrEnum):
    TRAIN = "train"
    TEST = "test"


class ExportFormat(StrEnum):
    JSONL = "jsonl"
    CSV = "csv"
    CEDAR_EXCHANGE_V1 = "cedar_exchange_v1"


class ExportStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class ProjectExportMode(StrEnum):
    DOWNLOAD = "download"
    MIGRATE = "migrate"


class MemberDiffStatus(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    UNCHANGED = "unchanged"


class DatasetErrorCode(StrEnum):
    FOLDER_NOT_FOUND = "datasets.folder_not_found"
    FOLDER_CYCLE = "datasets.folder_cycle"
    DATASET_NOT_FOUND = "datasets.not_found"
    VERSION_NOT_FOUND = "datasets.version_not_found"
    TEMPLATE_MISMATCH = "datasets.template_mismatch"
    NOT_ACCEPTED = "datasets.not_accepted"
    SPLIT_OVERLAP = "datasets.split_overlap"
    MEMBER_NOT_FOUND = "datasets.member_not_found"
    DUPLICATE_SAMPLE_KEY = "datasets.duplicate_sample_key"
    EMPTY_MEMBERS = "datasets.empty_members"
    EXPORT_NOT_FOUND = "datasets.export_not_found"
    IMPORT_MAPPING_INVALID = "datasets.import_mapping_invalid"
