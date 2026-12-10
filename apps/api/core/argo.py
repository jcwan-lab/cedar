"""Argo Workflows client abstraction: real HTTP Argo Server client + deterministic local WorkflowTemplate simulator."""

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Protocol
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from apps.api.core.settings import get_settings
from apps.api.core.storage import get_object_storage
from packages.contracts.evaluation import (
    EVAL_OUTPUTS_SCHEMA_VERSION,
    WER_CALCULATOR_VERSION,
    compute_asr_wer,
)


@dataclass
class ArgoWorkflowState:
    name: str
    namespace: str
    uid: str
    phase: str  # Pending | Running | Succeeded | Failed | Error | Stopped
    labels: dict[str, str] = field(default_factory=dict)
    node_diagnostics: list[dict[str, Any]] = field(default_factory=list)
    manifest: dict[str, Any] = field(default_factory=dict)


class ArgoClient(Protocol):
    def get_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None: ...
    def submit_workflow(self, namespace: str, manifest: dict[str, Any]) -> ArgoWorkflowState: ...
    def terminate_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None: ...


class HttpArgoClient:
    """Real Argo Server REST API client (argoproj.io/v1alpha1)."""

    def __init__(self, server_url: str, token: str | None = None) -> None:
        self.server_url = server_url.rstrip("/")
        self.token = token

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any] | None:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(f"{self.server_url}{path}", data=data, headers=self._headers(), method=method)
        try:
            with urlopen(req, timeout=15) as resp:  # noqa: S310
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            if err.code == 404:
                return None
            raise

    @staticmethod
    def _parse(doc: dict[str, Any]) -> ArgoWorkflowState:
        meta = doc.get("metadata") or {}
        status = doc.get("status") or {}
        nodes = status.get("nodes") or {}
        diags = [
            {
                "id": str(nid),
                "node": n.get("displayName") or nid,
                "phase": n.get("phase") or "Pending",
                "dependencies": list(n.get("children") or []),
                "message": n.get("message") or "",
                "started_at": n.get("startedAt"),
                "finished_at": n.get("finishedAt"),
            }
            for nid, n in nodes.items()
            if isinstance(n, dict)
        ]
        return ArgoWorkflowState(
            name=str(meta.get("name") or ""),
            namespace=str(meta.get("namespace") or ""),
            uid=str(meta.get("uid") or ""),
            phase=str(status.get("phase") or "Pending"),
            labels=dict(meta.get("labels") or {}),
            node_diagnostics=diags,
            manifest=doc,
        )

    def get_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None:
        doc = self._request("GET", f"/api/v1/workflows/{namespace}/{name}")
        return self._parse(doc) if doc is not None else None

    def submit_workflow(self, namespace: str, manifest: dict[str, Any]) -> ArgoWorkflowState:
        doc = self._request("POST", f"/api/v1/workflows/{namespace}", {"workflow": manifest})
        assert doc is not None
        return self._parse(doc)

    def terminate_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None:
        doc = self._request("PUT", f"/api/v1/workflows/{namespace}/{name}/terminate", {})
        return self._parse(doc) if doc is not None else None


class LocalSimulatedArgoClient:
    """Deterministic in-process Argo WorkflowTemplate executor backed by LocalFilesystemS3Storage.

    Executes the 3-stage prepare -> predict -> score pipeline against the frozen run_manifest_uri,
    enforces unique (namespace, name) idempotency, and supports fault hooks for E3/E4/reconcile tests.
    """

    def __init__(self) -> None:
        self._workflows: dict[tuple[str, str], ArgoWorkflowState] = {}
        self.submit_call_count: int = 0
        self.drop_prediction_keys: set[str] = set()
        self.hold_in_phase: str | None = None

    def reset(self) -> None:
        self._workflows.clear()
        self.submit_call_count = 0
        self.drop_prediction_keys.clear()
        self.hold_in_phase = None

    def delete_workflow(self, namespace: str, name: str) -> None:
        """Simulate Kubernetes TTL garbage collection cleaning up a workflow prematurely."""
        self._workflows.pop((namespace, name), None)

    def get_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None:
        return self._workflows.get((namespace, name))

    def submit_workflow(self, namespace: str, manifest: dict[str, Any]) -> ArgoWorkflowState:
        meta = manifest["metadata"]
        name = str(meta["name"])
        key = (namespace, name)
        if key in self._workflows:
            # Argo returns 409 AlreadyExists in k8s; returning existing keeps client simple if called directly
            return self._workflows[key]

        self.submit_call_count += 1
        uid = f"argo-uid-{uuid4().hex[:12]}"
        params = {
            p["name"]: p["value"]
            for p in manifest.get("spec", {}).get("arguments", {}).get("parameters", [])
        }
        state = ArgoWorkflowState(
            name=name,
            namespace=namespace,
            uid=uid,
            phase=self.hold_in_phase or "Pending",
            labels=dict(meta.get("labels") or {}),
            node_diagnostics=[{"node": "prepare", "phase": "Pending", "message": ""}],
            manifest=manifest,
        )
        self._workflows[key] = state

        if self.hold_in_phase is None:
            self._execute_pipeline(state, params)
        return state

    def _execute_pipeline(self, state: ArgoWorkflowState, params: dict[str, str]) -> None:
        """Execute prepare -> predict -> score using local S3 storage."""
        storage = get_object_storage()
        manifest_uri = params["run_manifest_uri"]
        output_prefix = params["output_prefix"].rstrip("/")
        # Strip s3://<bucket>/ prefix to resolve storage key
        prefix_marker = f"s3://{storage.bucket}/"
        manifest_key = manifest_uri[len(prefix_marker):] if manifest_uri.startswith(prefix_marker) else manifest_uri
        out_key_prefix = output_prefix[len(prefix_marker):] if output_prefix.startswith(prefix_marker) else output_prefix

        raw_manifest, _ = storage.get_object(manifest_key)
        run_manifest = json.loads(raw_manifest.decode("utf-8"))
        samples = run_manifest.get("samples") or []
        model_label = str((run_manifest.get("model") or {}).get("version_label") or "sim-model")

        predictions_lines: list[str] = []
        total_edits = 0
        total_ref_words = 0
        exact_matches = 0
        evaluated_count = 0

        for sample in samples:
            skey = str(sample["sample_key"])
            if skey in self.drop_prediction_keys:
                continue

            ref_ann = sample.get("annotation") or {}
            ref_transcript = ref_ann.get("transcript")
            if isinstance(ref_transcript, str):
                # Deterministic simulated ASR prediction (exact match for v2, minor substitution for v1)
                if "noisy" in model_label.lower() and len(ref_transcript.split()) > 1:
                    words = ref_transcript.split()
                    hyp_transcript = " ".join(words[:-1] + ["uh"])
                else:
                    hyp_transcript = ref_transcript
                wer, edits, ref_words = compute_asr_wer(ref_transcript, hyp_transcript)
                total_edits += edits
                total_ref_words += ref_words
                evaluated_count += 1
                pred_row = {
                    "sample_key": skey,
                    "prediction": {"transcript": hyp_transcript},
                    "is_empty": hyp_transcript.strip() == "",
                    "sample_metrics": {"wer": wer, "edits": edits, "ref_words": ref_words},
                }
            else:
                # Generic/dialogue evaluation: exact structural match check
                pred_ann = dict(ref_ann)
                matched = pred_ann == ref_ann
                if matched:
                    exact_matches += 1
                evaluated_count += 1
                pred_row = {
                    "sample_key": skey,
                    "prediction": pred_ann,
                    "is_empty": False,
                    "sample_metrics": {"exact_match": 1.0 if matched else 0.0},
                }
            predictions_lines.append(json.dumps(pred_row, ensure_ascii=False, separators=(",", ":")))

        predictions_bytes = ("\n".join(predictions_lines) + ("\n" if predictions_lines else "")).encode("utf-8")

        if total_ref_words > 0:
            overall_wer = round(total_edits / total_ref_words, 6)
            metrics_list = [
                {
                    "metric_key": "wer",
                    "value": overall_wer,
                    "unit": "ratio",
                    "direction": "lower_is_better",
                    "valid_sample_count": evaluated_count,
                    "calculator_version": WER_CALCULATOR_VERSION,
                }
            ]
        else:
            acc = round(exact_matches / evaluated_count, 6) if evaluated_count > 0 else 0.0
            metrics_list = [
                {
                    "metric_key": "exact_match",
                    "value": acc,
                    "unit": "ratio",
                    "direction": "higher_is_better",
                    "valid_sample_count": evaluated_count,
                    "calculator_version": "cedar-exact-v1",
                }
            ]

        metrics_bytes = json.dumps(
            {"metrics": metrics_list},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

        outputs_manifest_bytes = json.dumps(
            {
                "schema_version": EVAL_OUTPUTS_SCHEMA_VERSION,
                "metrics_file": "metrics.json",
                "predictions_file": "predictions.jsonl",
                "metrics_sha256": hashlib.sha256(metrics_bytes).hexdigest(),
                "predictions_sha256": hashlib.sha256(predictions_bytes).hexdigest(),
                "prediction_count": len(predictions_lines),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

        storage.put_object(f"{out_key_prefix}/predictions.jsonl", predictions_bytes, "application/x-ndjson")
        storage.put_object(f"{out_key_prefix}/metrics.json", metrics_bytes, "application/json")
        storage.put_object(f"{out_key_prefix}/outputs_manifest.json", outputs_manifest_bytes, "application/json")

        state.phase = "Succeeded"
        state.node_diagnostics = [
            {
                "id": "prepare",
                "node": "prepare",
                "phase": "Succeeded",
                "dependencies": [],
                "message": f"Loaded {len(samples)} frozen samples",
            },
            {
                "id": "predict",
                "node": "predict",
                "phase": "Succeeded",
                "dependencies": ["prepare"],
                "message": f"Predicted with {model_label}",
            },
            {
                "id": "score",
                "node": "score",
                "phase": "Succeeded",
                "dependencies": ["predict"],
                "message": f"Scored {len(predictions_lines)} rows",
            },
        ]

    def terminate_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None:
        state = self._workflows.get((namespace, name))
        if state is None:
            return None
        if state.phase not in {"Succeeded", "Failed", "Error"}:
            state.phase = "Stopped"
            state.node_diagnostics.append({"node": "terminate", "phase": "Stopped", "message": "Terminated by CEDAR"})
        return state


_LOCAL_ARGO_SIM = LocalSimulatedArgoClient()


def get_local_argo_simulator() -> LocalSimulatedArgoClient:
    return _LOCAL_ARGO_SIM


def get_argo_client() -> ArgoClient:
    cfg = get_settings().argo
    if cfg.mode == "http" and cfg.server_url:
        return HttpArgoClient(server_url=cfg.server_url, token=cfg.token)
    return _LOCAL_ARGO_SIM
