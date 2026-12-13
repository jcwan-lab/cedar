from dataclasses import dataclass
from enum import StrEnum
import hashlib
import json
from typing import Any
from uuid import UUID

COMPONENT_REGISTRY_VERSION = "1.0.0"

BUILTIN_DIALOGUE_TEMPLATE_ID = UUID("00000000-0000-4000-8000-000000000001")
BUILTIN_DIALOGUE_VERSION_V1_ID = UUID("00000000-0000-4000-8000-000000000002")


class ComponentType(StrEnum):
    TEXT = "text"
    AUDIO = "audio"
    AUDIO_LIST = "audio_list"
    IMAGE = "image"
    CHOICE = "choice"
    MULTI_CHOICE = "multi_choice"
    TRANSCRIPT = "transcript"
    NUMBER = "number"
    BOOLEAN = "boolean"
    GROUP = "group"


class VisibilityOperator(StrEnum):
    EQ = "eq"
    NEQ = "neq"
    IN = "in"
    NOT_IN = "not_in"
    EXISTS = "exists"
    EMPTY = "empty"


class ValidationErrorCode(StrEnum):
    REQUIRED = "validation.required"
    TYPE_MISMATCH = "validation.type_mismatch"
    ENUM_MISMATCH = "validation.enum_mismatch"
    MIN_LENGTH = "validation.min_length"
    MAX_LENGTH = "validation.max_length"
    MIN_ITEMS = "validation.min_items"
    UNKNOWN_COMPONENT = "template.unknown_component"
    DUPLICATE_KEY = "template.duplicate_key"
    INVALID_FIELD_REF = "template.invalid_field_ref"
    UNKNOWN_OPERATOR = "template.unknown_operator"
    VISIBILITY_CYCLE = "template.visibility_cycle"


@dataclass(frozen=True)
class FieldValidationIssue:
    path: str
    code: ValidationErrorCode
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"path": self.path, "code": self.code.value, "message": self.message}


def compute_schema_digest(
    renderer_key: str,
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
    ui_schema: dict[str, Any],
    component_registry_version: str = COMPONENT_REGISTRY_VERSION,
) -> str:
    canonical = json.dumps(
        {
            "renderer_key": renderer_key,
            "component_registry_version": component_registry_version,
            "input_schema": input_schema,
            "annotation_schema": annotation_schema,
            "ui_schema": ui_schema,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _collect_schema_field_paths(schema: dict[str, Any], prefix: str) -> set[str]:
    paths: set[str] = set()
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return paths
    for key, prop in properties.items():
        field_path = f"{prefix}.{key}"
        paths.add(field_path)
        if isinstance(prop, dict) and prop.get("type") == "object":
            paths.update(_collect_schema_field_paths(prop, field_path))
    return paths


def _detect_cycle(graph: dict[str, set[str]]) -> list[str]:
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited
    cycles: list[str] = []

    def dfs(node: str) -> bool:
        state[node] = 1
        for nxt in sorted(graph.get(node, ())):
            if nxt not in graph:
                continue
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                cycles.append(node)
                return True
            if nxt_state == 0 and dfs(nxt):
                return True
        state[node] = 2
        return False

    for node in sorted(graph):
        if state.get(node, 0) == 0:
            dfs(node)
    return cycles


def validate_template_definition(
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
    ui_schema: dict[str, Any],
) -> list[FieldValidationIssue]:
    """Validate template UI layout, registered components, field refs, and visibility rules."""
    issues: list[FieldValidationIssue] = []
    valid_components = {c.value for c in ComponentType}
    valid_operators = {op.value for op in VisibilityOperator}

    known_paths = _collect_schema_field_paths(input_schema, "input") | _collect_schema_field_paths(
        annotation_schema, "annotation"
    )
    items = ui_schema.get("items", [])
    if not isinstance(items, list):
        issues.append(
            FieldValidationIssue(
                path="ui_schema.items",
                code=ValidationErrorCode.TYPE_MISMATCH,
                message="ui_schema.items must be a list",
            )
        )
        return issues

    seen_keys: set[str] = set()
    dep_graph: dict[str, set[str]] = {}

    def walk_items(item_list: list[Any], base_path: str) -> None:
        for idx, item in enumerate(item_list):
            item_path = f"{base_path}[{idx}]"
            if not isinstance(item, dict):
                issues.append(
                    FieldValidationIssue(
                        path=item_path,
                        code=ValidationErrorCode.TYPE_MISMATCH,
                        message="UI item must be an object",
                    )
                )
                continue

            comp_type = item.get("component")
            if comp_type not in valid_components:
                issues.append(
                    FieldValidationIssue(
                        path=f"{item_path}.component",
                        code=ValidationErrorCode.UNKNOWN_COMPONENT,
                        message=f"Unknown component '{comp_type}'",
                    )
                )

            field_key = item.get("key")
            if isinstance(field_key, str) and field_key:
                if field_key in seen_keys:
                    issues.append(
                        FieldValidationIssue(
                            path=f"{item_path}.key",
                            code=ValidationErrorCode.DUPLICATE_KEY,
                            message=f"Duplicate UI item key '{field_key}'",
                        )
                    )
                seen_keys.add(field_key)

            field_ref = item.get("field")
            if isinstance(field_ref, str) and field_ref:
                if field_ref not in known_paths:
                    issues.append(
                        FieldValidationIssue(
                            path=f"{item_path}.field",
                            code=ValidationErrorCode.INVALID_FIELD_REF,
                            message=f"Field reference '{field_ref}' is not declared in input_schema or annotation_schema",
                        )
                    )

            media_ref = item.get("media_field")
            if isinstance(media_ref, str) and media_ref and media_ref not in known_paths:
                issues.append(
                    FieldValidationIssue(
                        path=f"{item_path}.media_field",
                        code=ValidationErrorCode.INVALID_FIELD_REF,
                        message=f"Media binding '{media_ref}' is not declared in schema",
                    )
                )

            visible_when = item.get("visible_when")
            if isinstance(visible_when, dict):
                op = visible_when.get("op")
                ref = visible_when.get("field")
                if op not in valid_operators:
                    issues.append(
                        FieldValidationIssue(
                            path=f"{item_path}.visible_when.op",
                            code=ValidationErrorCode.UNKNOWN_OPERATOR,
                            message=f"Unsupported visibility operator '{op}'",
                        )
                    )
                if not isinstance(ref, str) or ref not in known_paths:
                    issues.append(
                        FieldValidationIssue(
                            path=f"{item_path}.visible_when.field",
                            code=ValidationErrorCode.INVALID_FIELD_REF,
                            message=f"Visibility field reference '{ref}' does not exist",
                        )
                    )
                elif isinstance(field_ref, str) and field_ref:
                    dep_graph.setdefault(field_ref, set()).add(ref)

            children = item.get("children")
            if isinstance(children, list):
                walk_items(children, f"{item_path}.children")

    walk_items(items, "ui_schema.items")

    for cycle_field in _detect_cycle(dep_graph):
        issues.append(
            FieldValidationIssue(
                path=cycle_field,
                code=ValidationErrorCode.VISIBILITY_CYCLE,
                message=f"Visibility condition cycle detected involving '{cycle_field}'",
            )
        )

    return issues


def _matches_type(value: Any, expected_type: str) -> bool:
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def _validate_node(schema: dict[str, Any], value: Any, path: str, issues: list[FieldValidationIssue]) -> None:
    expected_type = schema.get("type")
    if isinstance(expected_type, str) and not _matches_type(value, expected_type):
        issues.append(
            FieldValidationIssue(
                path=path,
                code=ValidationErrorCode.TYPE_MISMATCH,
                message=f"Expected {expected_type}",
            )
        )
        return

    allowed_enum = schema.get("enum")
    if isinstance(allowed_enum, list) and value not in allowed_enum:
        issues.append(
            FieldValidationIssue(
                path=path,
                code=ValidationErrorCode.ENUM_MISMATCH,
                message=f"Value must be one of {allowed_enum}",
            )
        )
        return

    if isinstance(value, str):
        min_length = schema.get("minLength")
        if isinstance(min_length, int) and len(value) < min_length:
            issues.append(
                FieldValidationIssue(
                    path=path,
                    code=ValidationErrorCode.MIN_LENGTH,
                    message=f"Must be at least {min_length} characters",
                )
            )
        max_length = schema.get("maxLength")
        if isinstance(max_length, int) and len(value) > max_length:
            issues.append(
                FieldValidationIssue(
                    path=path,
                    code=ValidationErrorCode.MAX_LENGTH,
                    message=f"Must be at most {max_length} characters",
                )
            )

    if isinstance(value, list):
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(value) < min_items:
            issues.append(
                FieldValidationIssue(
                    path=path,
                    code=ValidationErrorCode.MIN_ITEMS,
                    message=f"Must contain at least {min_items} item(s)",
                )
            )
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, elem in enumerate(value):
                _validate_node(item_schema, elem, f"{path}[{idx}]", issues)

    if isinstance(value, dict):
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        if isinstance(required, list):
            for req_key in sorted(k for k in required if isinstance(k, str)):
                if req_key not in value or value[req_key] is None or value[req_key] == "":
                    issues.append(
                        FieldValidationIssue(
                            path=f"{path}.{req_key}",
                            code=ValidationErrorCode.REQUIRED,
                            message=f"Field '{req_key}' is required",
                        )
                    )
        if isinstance(properties, dict):
            for prop_key in sorted(properties.keys()):
                prop_schema = properties[prop_key]
                if prop_key not in value or value[prop_key] is None or value[prop_key] == "":
                    continue
                if isinstance(prop_schema, dict):
                    _validate_node(prop_schema, value[prop_key], f"{path}.{prop_key}", issues)


def validate_sample_payload(
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
    input_payload: dict[str, Any],
    annotation_payload: dict[str, Any] | None = None,
) -> list[FieldValidationIssue]:
    """Validate sample input and optional annotation payload with deterministic field paths."""
    issues: list[FieldValidationIssue] = []
    _validate_node(input_schema, input_payload, "input", issues)
    if annotation_payload is not None:
        _validate_node(annotation_schema, annotation_payload, "annotation", issues)
    return issues


def builtin_dialogue_schemas() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    input_schema: dict[str, Any] = {
        "type": "object",
        "required": ["conversation_id"],
        "properties": {
            "conversation_id": {"type": "string", "minLength": 1},
            "system_prompt": {"type": "string"},
        },
    }
    annotation_schema: dict[str, Any] = {
        "type": "object",
        "required": ["nodes", "edges"],
        "properties": {
            "nodes": {"type": "array", "minItems": 1},
            "edges": {"type": "array"},
        },
    }
    ui_schema: dict[str, Any] = {
        "items": [
            {"key": "conversation_id", "component": "text", "field": "input.conversation_id", "label": "Conversation ID"},
            {"key": "system_prompt", "component": "text", "field": "input.system_prompt", "label": "System Prompt"},
        ]
    }
    return input_schema, annotation_schema, ui_schema
