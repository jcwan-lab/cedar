"""Dataset 3-layer version hashing (cedar-sample-v1 / cedar-manifest-v1) and JSONL/CSV forward & reverse mapping."""

import csv
from decimal import Decimal
import hashlib
import io
import json
from typing import Any

from packages.contracts.dialogue import canonicalize_dialogue_graph

SAMPLE_HASH_RULE = "cedar-sample-v1"
MANIFEST_HASH_RULE = "cedar-manifest-v1"
EXPORTER_VERSION = "1.0.0"


def _normalize_decimal(value: float | Decimal) -> str:
    d = Decimal(str(value))
    if d == 0:
        return "0"
    normalized = format(d.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return "0" if normalized in {"", "-0"} else normalized


def _normalize_value(value: Any) -> Any:
    """Recursively normalize numbers and replace media objects with canonical sha256 digests."""
    if value is None or isinstance(value, bool) or isinstance(value, str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, (float, Decimal)):
        return _normalize_decimal(value)
    if isinstance(value, list):
        return [_normalize_value(item) for item in value]
    if isinstance(value, dict):
        # Media reference normalization (supports single audio object or elements inside multi-audio arrays)
        if "sha256" in value and ("storage_key" in value or "url" in value or "filename" in value):
            normalized_media: dict[str, Any] = {"media_sha256": str(value["sha256"]).lower()}
            for keep_key in ("label", "channel", "audio_key", "mime_type"):
                if keep_key in value and value[keep_key] is not None:
                    normalized_media[keep_key] = _normalize_value(value[keep_key])
            return normalized_media
        return {str(k): _normalize_value(v) for k, v in value.items()}
    return value


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sample_digest(
    *,
    input_payload: dict[str, Any],
    annotation_payload: dict[str, Any],
    is_dialogue_graph: bool = False,
    rule_version: str = SAMPLE_HASH_RULE,
) -> str:
    """Layer 2 hash: canonicalize sample input + frozen annotation (recursively replacing media with sha256)."""
    norm_input = _normalize_value(input_payload)
    if is_dialogue_graph:
        raw_graph = annotation_payload.get("graph") if isinstance(annotation_payload.get("graph"), dict) else annotation_payload
        norm_ann: Any = {"graph": _normalize_value(canonicalize_dialogue_graph(raw_graph))}
    else:
        norm_ann = _normalize_value(annotation_payload)

    envelope = {
        "rule": rule_version,
        "input": norm_input,
        "annotation": norm_ann,
    }
    return hashlib.sha256(_canonical_json_bytes(envelope)).hexdigest()


def compute_manifest_digest(
    *,
    purpose: str,
    template_id: str,
    template_version: str,
    members: list[tuple[str, str]],
    rule_version: str = MANIFEST_HASH_RULE,
) -> str:
    """Layer 3 hash: sort members by UTF-8 bytes of stable_sample_key, reject duplicates, SHA-256."""
    seen: set[str] = set()
    for key, _ in members:
        if key in seen:
            raise ValueError(f"Duplicate stable_sample_key in version manifest: '{key}'")
        seen.add(key)

    ordered = sorted(members, key=lambda pair: pair[0].encode("utf-8"))
    envelope = {
        "rule": rule_version,
        "purpose": purpose,
        "template_id": template_id,
        "template_version": template_version,
        "members": [{"stable_sample_key": k, "sample_digest": d} for k, d in ordered],
    }
    return hashlib.sha256(_canonical_json_bytes(envelope)).hexdigest()


def _get_nested(obj: dict[str, Any], dotted_path: str) -> Any:
    curr: Any = obj
    for part in dotted_path.split("."):
        if not isinstance(curr, dict) or part not in curr:
            return None
        curr = curr[part]
    return curr


def _set_nested(obj: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    curr = obj
    for part in parts[:-1]:
        nxt = curr.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            curr[part] = nxt
        curr = nxt
    curr[parts[-1]] = value


def _apply_transform(
    value: Any,
    rule: dict[str, Any],
    media_lookup: dict[str, dict[str, Any]] | None = None,
) -> Any:
    if value is None:
        return None
    op = rule.get("op")
    if op == "split":
        sep = str(rule.get("delimiter", "|"))
        items = [part.strip() for part in str(value).split(sep) if part.strip()]
        if rule.get("bind_media") and media_lookup is not None:
            bound: list[dict[str, Any]] = []
            for filename in items:
                if filename not in media_lookup:
                    raise ValueError(f"Missing media asset '{filename}' for split audio field")
                bound.append(dict(media_lookup[filename]))
            return bound
        return items
    if op == "join":
        sep = str(rule.get("delimiter", "|"))
        if isinstance(value, list):
            parts: list[str] = []
            for elem in value:
                if isinstance(elem, dict):
                    parts.append(str(elem.get("filename") or elem.get("storage_key") or elem.get("sha256") or ""))
                else:
                    parts.append(str(elem))
            return sep.join(parts)
        return str(value)
    if op == "scale":
        factor = float(rule.get("factor", 1.0))
        if isinstance(value, list):
            sub_fields = rule.get("fields", [])
            out_list: list[Any] = []
            for elem in value:
                if isinstance(elem, dict) and sub_fields:
                    copied = dict(elem)
                    for sf in sub_fields:
                        if sf in copied and isinstance(copied[sf], (int, float)):
                            copied[sf] = round(float(copied[sf]) * factor, 6)
                    out_list.append(copied)
                elif isinstance(elem, (int, float)):
                    out_list.append(round(float(elem) * factor, 6))
                else:
                    out_list.append(elem)
            return out_list
        if isinstance(value, (int, float)):
            return round(float(value) * factor, 6)
        if isinstance(value, str) and value.strip():
            return round(float(value.strip()) * factor, 6)
        return value
    if op == "enum_map":
        mapping = rule.get("mapping", {})
        if isinstance(value, list):
            return [mapping.get(str(v), v) for v in value]
        return mapping.get(str(value), value)
    if op == "parse_json":
        return json.loads(value) if isinstance(value, str) and value.strip() else value
    if op == "to_json":
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if op == "bind_media" and media_lookup is not None:
        key = str(value).strip()
        if key not in media_lookup:
            raise ValueError(f"Missing media asset '{key}'")
        return dict(media_lookup[key])
    return value


def parse_and_map_import_rows(
    *,
    file_format: str,
    content: str,
    sample_key_field: str,
    input_mapping: dict[str, Any],
    annotation_mapping: dict[str, Any],
    media_lookup: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Parse JSONL or CSV metadata and apply explicit forward mappings (including CSV split multi-audio)."""
    raw_rows: list[dict[str, Any]] = []
    if file_format == "csv":
        reader = csv.DictReader(io.StringIO(content))
        for row in reader:
            raw_rows.append(dict(row))
    elif file_format == "jsonl":
        for line_no, line in enumerate(content.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            parsed = json.loads(stripped)
            if not isinstance(parsed, dict):
                raise ValueError(f"Line {line_no} is not a JSON object")
            raw_rows.append(parsed)
    else:
        raise ValueError(f"Unsupported import format '{file_format}'")

    mapped: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows, start=1):
        sample_key = _get_nested(row, sample_key_field)
        if not sample_key or not str(sample_key).strip():
            raise ValueError(f"Row {idx} is missing sample key field '{sample_key_field}'")

        input_out: dict[str, Any] = {}
        for target_field, spec in input_mapping.items():
            if isinstance(spec, str):
                val = _get_nested(row, spec)
            else:
                val = _get_nested(row, str(spec["source"]))
                val = _apply_transform(val, spec, media_lookup=media_lookup)
            if val is not None:
                _set_nested(input_out, target_field, val)

        ann_out: dict[str, Any] = {}
        for target_field, spec in annotation_mapping.items():
            if isinstance(spec, str):
                val = _get_nested(row, spec)
            else:
                val = _get_nested(row, str(spec["source"]))
                val = _apply_transform(val, spec, media_lookup=media_lookup)
            if val is not None:
                _set_nested(ann_out, target_field, val)

        mapped.append(
            {
                "stable_sample_key": str(sample_key).strip(),
                "input_payload": input_out,
                "annotation_payload": ann_out if ann_out else None,
            }
        )
    return mapped


def apply_reverse_export_mapping(
    *,
    records: list[dict[str, Any]],
    export_format: str,
    field_mapping: dict[str, Any],
) -> str:
    """Apply reverse mapping from canonical CEDAR sample records to external JSONL or CSV output."""
    transformed_rows: list[dict[str, Any]] = []
    for record in records:
        if not field_mapping:
            transformed_rows.append(record)
            continue
        out_row: dict[str, Any] = {}
        for target_col, spec in field_mapping.items():
            if isinstance(spec, str):
                val = _get_nested(record, spec)
            else:
                val = _get_nested(record, str(spec["source"]))
                val = _apply_transform(val, spec)
            _set_nested(out_row, target_col, val)
        transformed_rows.append(out_row)

    if export_format == "jsonl":
        lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in transformed_rows]
        return "\n".join(lines) + ("\n" if lines else "")

    if export_format == "csv":
        if not transformed_rows:
            return ""
        fieldnames = list(transformed_rows[0].keys())
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in transformed_rows:
            flat = {
                k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else ("" if v is None else v))
                for k, v in r.items()
            }
            writer.writerow(flat)
        return buf.getvalue()

    raise ValueError(f"Unsupported export format '{export_format}'")
