"""Argo Workflows Runner lint, deterministic workflow manifests, ASR WER scoring, and outputs validation (E1-E5)."""

import hashlib
import json
import re
from typing import Any
from uuid import UUID

EVAL_OUTPUTS_SCHEMA_VERSION = "cedar-eval-outputs-v1"
WER_CALCULATOR_VERSION = "cedar-wer-v1"

_DNS_LABEL_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
_SHA256_IMAGE_RE = re.compile(r"@sha256:[0-9a-f]{64}$")


def canonical_json_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def lint_runner_workflow_template(spec: dict[str, Any]) -> tuple[list[str], list[str], str]:
    """Lint an Argo WorkflowTemplate spec, extract pinned image digests, and return (errors, image_digests, spec_digest)."""
    errors: list[str] = []
    image_digests: list[str] = []

    if spec.get("apiVersion") != "argoproj.io/v1alpha1":
        errors.append("apiVersion must be 'argoproj.io/v1alpha1'")
    if spec.get("kind") != "WorkflowTemplate":
        errors.append("kind must be 'WorkflowTemplate'")

    inner = spec.get("spec")
    if not isinstance(inner, dict):
        errors.append("spec must be an object")
        return errors, image_digests, canonical_json_sha256(spec)

    args = inner.get("arguments")
    params = args.get("parameters") if isinstance(args, dict) else None
    param_names = {
        str(p.get("name"))
        for p in (params if isinstance(params, list) else [])
        if isinstance(p, dict) and p.get("name")
    }
    for required_param in ("run_manifest_uri", "output_prefix"):
        if required_param not in param_names:
            errors.append(f"spec.arguments.parameters must declare '{required_param}'")

    templates = inner.get("templates")
    if not isinstance(templates, list) or not templates:
        errors.append("spec.templates must be a non-empty list")
    else:
        for idx, tpl in enumerate(templates):
            if not isinstance(tpl, dict):
                errors.append(f"spec.templates[{idx}] must be an object")
                continue
            container = tpl.get("container")
            if isinstance(container, dict):
                image = str(container.get("image") or "").strip()
                if not image:
                    errors.append(f"spec.templates[{idx}].container.image is required")
                elif image.endswith(":latest") or ":latest@" in image:
                    errors.append(f"spec.templates[{idx}].container.image forbids ':latest' tag")
                elif not _SHA256_IMAGE_RE.search(image):
                    errors.append(
                        f"spec.templates[{idx}].container.image must be pinned with '@sha256:<64-hex>' digest"
                    )
                else:
                    image_digests.append(image)

    return errors, sorted(set(image_digests)), canonical_json_sha256(spec)


def validate_model_version_reproducibility(
    *,
    source_type: str,
    image_digest: str | None,
    endpoint_url: str | None,
    endpoint_version: str | None,
    reproducibility_note: str,
) -> list[str]:
    """Ensure model versions never rely on ':latest' and record verifiable version or explicit limitations."""
    errors: list[str] = []
    if source_type == "container_image":
        if not image_digest:
            errors.append("container_image model requires image_digest pinned with '@sha256:...'")
        elif ":latest" in image_digest:
            errors.append("model image_digest forbids ':latest'")
        elif not _SHA256_IMAGE_RE.search(image_digest):
            errors.append("model image_digest must end with '@sha256:<64-hex>'")
    elif source_type == "managed_service":
        if not endpoint_version or endpoint_version.strip().lower() == "latest":
            errors.append("managed_service model requires a concrete endpoint_version (not 'latest')")
    elif source_type == "dynamic_endpoint":
        if not endpoint_url:
            errors.append("dynamic_endpoint model requires endpoint_url")
        has_ver = bool(endpoint_version and endpoint_version.strip().lower() != "latest")
        if not has_ver and not reproducibility_note.strip():
            errors.append(
                "dynamic_endpoint model requires either a verifiable endpoint_version or an explicit reproducibility_note"
            )
    else:
        errors.append(f"Unsupported model source_type '{source_type}'")
    return errors


def build_deterministic_workflow_name(attempt_id: UUID, attempt_number: int) -> str:
    """Generate a deterministic RFC-1123 Argo Workflow name per attempt_id for E3 idempotency."""
    short = attempt_id.hex[:16]
    name = f"eval-{short}-a{attempt_number}"
    if not _DNS_LABEL_RE.match(name):
        raise ValueError(f"Invalid generated Argo workflow name '{name}'")
    return name


def build_argo_workflow_manifest(
    *,
    workflow_name: str,
    namespace: str,
    workflow_template_name: str,
    run_id: UUID,
    attempt_id: UUID,
    run_manifest_uri: str,
    output_prefix: str,
    declared_inputs: dict[str, Any],
) -> dict[str, Any]:
    """Build native Argo Workflow submission manifest using workflowTemplateRef (only declared business inputs)."""
    parameters: list[dict[str, str]] = [
        {"name": "run_manifest_uri", "value": run_manifest_uri},
        {"name": "output_prefix", "value": output_prefix},
    ]
    for key in sorted(declared_inputs.keys()):
        if key in {"run_manifest_uri", "output_prefix"}:
            continue
        val = declared_inputs[key]
        str_val = val if isinstance(val, str) else json.dumps(val, sort_keys=True, ensure_ascii=False)
        parameters.append({"name": key, "value": str_val})

    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Workflow",
        "metadata": {
            "name": workflow_name,
            "namespace": namespace,
            "labels": {
                "cedar.run_id": str(run_id),
                "cedar.attempt_id": str(attempt_id),
            },
        },
        "spec": {
            "workflowTemplateRef": {
                "name": workflow_template_name,
            },
            "arguments": {
                "parameters": parameters,
            },
        },
    }


def compute_asr_wer(reference: str, hypothesis: str) -> tuple[float, int, int]:
    """Compute Word Error Rate (edit_distance / ref_words) returning (wer, edits, ref_word_count)."""
    ref_words = reference.strip().lower().split()
    hyp_words = hypothesis.strip().lower().split()
    if not ref_words:
        return (0.0 if not hyp_words else 1.0), len(hyp_words), 0

    rows = len(ref_words) + 1
    cols = len(hyp_words) + 1
    dp = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        dp[i][0] = i
    for j in range(cols):
        dp[0][j] = j

    for i in range(1, rows):
        for j in range(1, cols):
            cost = 0 if ref_words[i - 1] == hyp_words[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)

    edits = dp[-1][-1]
    return round(edits / len(ref_words), 6), edits, len(ref_words)


def validate_evaluation_outputs(
    *,
    expected_sample_keys: set[str],
    outputs_manifest: dict[str, Any],
    metrics_raw: bytes,
    predictions_raw: bytes,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate outputs_manifest, metrics.json, and predictions.jsonl against frozen test keys (E4, E5).

    Returns (alerts, parsed_metrics, parsed_predictions).
    Alerts are structured & localizable: {code, sample_key, params, message}.
    """
    alerts: list[dict[str, Any]] = []
    parsed_metrics: list[dict[str, Any]] = []
    parsed_predictions: list[dict[str, Any]] = []

    if outputs_manifest.get("schema_version") != EVAL_OUTPUTS_SCHEMA_VERSION:
        alerts.append(
            {
                "code": "eval.alert.schema_mismatch",
                "sample_key": None,
                "params": {"expected": EVAL_OUTPUTS_SCHEMA_VERSION, "actual": str(outputs_manifest.get("schema_version"))},
                "message": f"Unexpected outputs manifest schema_version: {outputs_manifest.get('schema_version')}",
            }
        )

    metrics_sha = hashlib.sha256(metrics_raw).hexdigest()
    preds_sha = hashlib.sha256(predictions_raw).hexdigest()

    if outputs_manifest.get("metrics_sha256") and outputs_manifest["metrics_sha256"] != metrics_sha:
        alerts.append(
            {
                "code": "eval.alert.artifact_digest_mismatch",
                "sample_key": None,
                "params": {"artifact": "metrics.json"},
                "message": "metrics.json SHA-256 does not match outputs manifest",
            }
        )
    if outputs_manifest.get("predictions_sha256") and outputs_manifest["predictions_sha256"] != preds_sha:
        alerts.append(
            {
                "code": "eval.alert.artifact_digest_mismatch",
                "sample_key": None,
                "params": {"artifact": "predictions.jsonl"},
                "message": "predictions.jsonl SHA-256 does not match outputs manifest",
            }
        )

    try:
        metrics_doc = json.loads(metrics_raw.decode("utf-8"))
        metrics_list = metrics_doc.get("metrics") if isinstance(metrics_doc, dict) else None
        if not isinstance(metrics_list, list) or not metrics_list:
            alerts.append(
                {
                    "code": "eval.alert.metrics_empty",
                    "sample_key": None,
                    "params": {},
                    "message": "metrics.json must contain a non-empty 'metrics' list",
                }
            )
        else:
            metric_keys: set[str] = set()
            for item in metrics_list:
                if not isinstance(item, dict) or "metric_key" not in item or "value" not in item:
                    alerts.append(
                        {
                            "code": "eval.alert.metric_malformed",
                            "sample_key": None,
                            "params": {},
                            "message": "Each metric entry requires 'metric_key' and 'value'",
                        }
                    )
                    continue
                key = item["metric_key"]
                if not isinstance(key, str) or not key.strip() or len(key) > 128 or key in metric_keys:
                    alerts.append(
                        {
                            "code": "eval.alert.metric_malformed",
                            "sample_key": None,
                            "params": {},
                            "message": "metric_key must be a unique, non-empty string of at most 128 characters",
                        }
                    )
                    continue
                metric_keys.add(key)
                count = item.get("valid_sample_count", len(expected_sample_keys))
                if type(count) is not int or not 0 <= count <= len(expected_sample_keys):
                    alerts.append(
                        {
                            "code": "eval.alert.metric_malformed",
                            "sample_key": None,
                            "params": {},
                            "message": "valid_sample_count must be an integer between zero and the frozen sample count",
                        }
                    )
                    continue
                parsed_metrics.append(item)
    except (UnicodeDecodeError, ValueError) as exc:
        alerts.append(
            {
                "code": "eval.alert.metrics_unreadable",
                "sample_key": None,
                "params": {"error": str(exc)},
                "message": f"Unable to parse metrics.json: {exc}",
            }
        )

    seen_keys: set[str] = set()
    for line_no, raw_line in enumerate(predictions_raw.decode("utf-8", errors="replace").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except ValueError as exc:
            alerts.append(
                {
                    "code": "eval.alert.prediction_malformed",
                    "sample_key": None,
                    "params": {"line": line_no, "error": str(exc)},
                    "message": f"Invalid JSON at predictions.jsonl line {line_no}",
                }
            )
            continue

        sample_key = str(row.get("sample_key") or "").strip()
        if not sample_key:
            alerts.append(
                {
                    "code": "eval.alert.prediction_missing_key",
                    "sample_key": None,
                    "params": {"line": line_no},
                    "message": f"Missing sample_key at predictions.jsonl line {line_no}",
                }
            )
            continue

        if sample_key in seen_keys:
            alerts.append(
                {
                    "code": "eval.alert.duplicate_prediction",
                    "sample_key": sample_key,
                    "params": {"sample_key": sample_key},
                    "message": f"Duplicate prediction for sample '{sample_key}'",
                }
            )
            continue

        if sample_key not in expected_sample_keys:
            alerts.append(
                {
                    "code": "eval.alert.unexpected_sample",
                    "sample_key": sample_key,
                    "params": {"sample_key": sample_key},
                    "message": f"Prediction sample '{sample_key}' is not in the frozen test dataset version",
                }
            )
            continue

        seen_keys.add(sample_key)
        parsed_predictions.append(row)

    for missing_key in sorted(expected_sample_keys - seen_keys):
        alerts.append(
            {
                "code": "eval.alert.missing_prediction",
                "sample_key": missing_key,
                "params": {"sample_key": missing_key},
                "message": f"Missing prediction for test sample '{missing_key}'",
            }
        )

    declared_rows = outputs_manifest.get("prediction_count")
    if declared_rows is not None and int(declared_rows) != len(parsed_predictions):
        alerts.append(
            {
                "code": "eval.alert.row_count_mismatch",
                "sample_key": None,
                "params": {"expected": int(declared_rows), "actual": len(parsed_predictions)},
                "message": f"Manifest declares {declared_rows} predictions but found {len(parsed_predictions)}",
            }
        )

    return alerts, parsed_metrics, parsed_predictions
