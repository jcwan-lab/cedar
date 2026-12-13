"""Argo Workflows client abstraction: real HTTP Argo Server client + deterministic local WorkflowTemplate simulator."""

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Protocol
from uuid import uuid4

try:
    import httpx
except ImportError:  # pragma: no cover - project installs httpx2
    import httpx2 as httpx

from apps.api.core.settings import get_settings
from apps.api.core.storage import get_object_storage
from packages.contracts.evaluation import (
    EVAL_OUTPUTS_SCHEMA_VERSION,
    WER_CALCULATOR_VERSION,
    compute_asr_wer,
)

_STRUCTURAL_NODE_TYPES = {"DAG", "Steps", "StepGroup"}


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
    def upsert_workflow_template(self, namespace: str, spec: dict[str, Any]) -> dict[str, Any]: ...
    def get_pod_logs(
        self,
        namespace: str,
        workflow_name: str,
        pod_name: str,
        container: str = "main",
    ) -> list[str]: ...
    def retry_workflow(
        self,
        namespace: str,
        name: str,
        *,
        restart_successful: bool = False,
        node_field_selector: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> ArgoWorkflowState | None: ...


class HttpArgoClient:
    """Real Argo Server REST API client (argoproj.io/v1alpha1) backed by httpx."""

    def __init__(
        self,
        server_url: str,
        token: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.token = token
        self._transport = transport
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _client(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=self._timeout)

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any] | None:
        url = f"{self.server_url}{path}"
        with self._client() as client:
            resp = client.request(
                method,
                url,
                json=body,
                params=params,
                headers=self._headers(),
            )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        if not resp.content:
            return {}
        return resp.json()

    @staticmethod
    def _parse(doc: dict[str, Any]) -> ArgoWorkflowState:
        meta = doc.get("metadata") or {}
        status = doc.get("status") or {}
        raw_nodes = status.get("nodes") or {}
        dict_nodes: dict[str, dict[str, Any]] = {
            str(nid): n for nid, n in raw_nodes.items() if isinstance(n, dict)
        }

        has_non_structural = any(
            str(n.get("type") or "") not in _STRUCTURAL_NODE_TYPES for n in dict_nodes.values()
        )
        id_to_name: dict[str, str] = {
            nid: str(n.get("displayName") or nid) for nid, n in dict_nodes.items()
        }

        # Invert outgoing `children` edges into incoming upstream `dependencies`.
        upstream_by_id: dict[str, list[str]] = {nid: [] for nid in dict_nodes}
        for nid, n in dict_nodes.items():
            node_type = str(n.get("type") or "")
            if has_non_structural and node_type in _STRUCTURAL_NODE_TYPES:
                continue
            parent_name = id_to_name[nid]
            for child_id in n.get("children") or []:
                cid = str(child_id)
                if cid in upstream_by_id and parent_name not in upstream_by_id[cid]:
                    upstream_by_id[cid].append(parent_name)

        diags: list[dict[str, Any]] = []
        for nid, n in dict_nodes.items():
            node_type = str(n.get("type") or "")
            if has_non_structural and node_type in _STRUCTURAL_NODE_TYPES:
                continue
            deps = list(upstream_by_id.get(nid, []))
            for raw_dep in n.get("dependencies") or []:
                dep_name = id_to_name.get(str(raw_dep), str(raw_dep))
                if dep_name not in deps:
                    deps.append(dep_name)
            diags.append(
                {
                    "id": nid,
                    "node": id_to_name[nid],
                    "phase": n.get("phase") or "Pending",
                    "dependencies": deps,
                    "message": n.get("message") or "",
                    "started_at": n.get("startedAt"),
                    "finished_at": n.get("finishedAt"),
                }
            )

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

    def upsert_workflow_template(self, namespace: str, spec: dict[str, Any]) -> dict[str, Any]:
        template_doc = json.loads(json.dumps(spec))
        meta = dict(template_doc.get("metadata") or {})
        name = str(meta.get("name") or "").strip()
        if not name:
            raise ValueError("WorkflowTemplate spec must include metadata.name")
        meta["namespace"] = namespace
        template_doc["metadata"] = meta

        existing = self._request("GET", f"/api/v1/workflow-templates/{namespace}/{name}")
        if existing is not None:
            existing_rv = (existing.get("metadata") or {}).get("resourceVersion")
            if existing_rv:
                template_doc["metadata"]["resourceVersion"] = existing_rv
            updated = self._request(
                "PUT",
                f"/api/v1/workflow-templates/{namespace}/{name}",
                {"template": template_doc},
            )
            assert updated is not None
            return updated

        created = self._request(
            "POST",
            f"/api/v1/workflow-templates/{namespace}",
            {"template": template_doc},
        )
        assert created is not None
        return created

    def get_pod_logs(
        self,
        namespace: str,
        workflow_name: str,
        pod_name: str,
        container: str = "main",
    ) -> list[str]:
        url = f"{self.server_url}/api/v1/workflows/{namespace}/{workflow_name}/log"
        headers = {"Accept": "application/json, text/plain"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        with self._client() as client:
            resp = client.get(
                url,
                params={"podName": pod_name, "logOptions.container": container},
                headers=headers,
            )
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        lines: list[str] = []
        for raw_line in resp.text.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict) and isinstance(parsed.get("result"), dict) and "content" in parsed["result"]:
                    lines.append(str(parsed["result"]["content"]))
                    continue
            except ValueError:
                pass
            lines.append(raw_line)
        return lines

    def retry_workflow(
        self,
        namespace: str,
        name: str,
        *,
        restart_successful: bool = False,
        node_field_selector: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> ArgoWorkflowState | None:
        body: dict[str, Any] = {
            "name": name,
            "namespace": namespace,
            "restartSuccessful": restart_successful,
        }
        if node_field_selector:
            body["nodeFieldSelector"] = node_field_selector
        if parameters:
            body["parameters"] = [
                f"{k}={v if isinstance(v, str) else json.dumps(v, sort_keys=True, ensure_ascii=False)}"
                for k, v in sorted(parameters.items())
            ]
        doc = self._request("PUT", f"/api/v1/workflows/{namespace}/{name}/retry", body)
        return self._parse(doc) if doc is not None else None


class LocalSimulatedArgoClient:
    """Deterministic in-process Argo WorkflowTemplate executor backed by LocalFilesystemS3Storage.

    Executes the 3-stage prepare -> predict -> score pipeline against the frozen run_manifest_uri,
    enforces unique (namespace, name) idempotency, and supports fault hooks for E3/E4/reconcile tests.
    """

    def __init__(self) -> None:
        self._workflows: dict[tuple[str, str], ArgoWorkflowState] = {}
        self._templates: dict[tuple[str, str], dict[str, Any]] = {}
        self.submit_call_count: int = 0
        self.drop_prediction_keys: set[str] = set()
        self.hold_in_phase: str | None = None

    def reset(self) -> None:
        self._workflows.clear()
        self._templates.clear()
        self.submit_call_count = 0
        self.drop_prediction_keys.clear()
        self.hold_in_phase = None

    def delete_workflow(self, namespace: str, name: str) -> None:
        """Simulate Kubernetes TTL garbage collection cleaning up a workflow prematurely."""
        self._workflows.pop((namespace, name), None)

    def get_workflow(self, namespace: str, name: str) -> ArgoWorkflowState | None:
        return self._workflows.get((namespace, name))

    def upsert_workflow_template(self, namespace: str, spec: dict[str, Any]) -> dict[str, Any]:
        name = str((spec.get("metadata") or {}).get("name") or "unnamed")
        self._templates[(namespace, name)] = dict(spec)
        return dict(spec)

    def get_pod_logs(
        self,
        namespace: str,
        workflow_name: str,
        pod_name: str,
        container: str = "main",
    ) -> list[str]:
        _ = (namespace, workflow_name, pod_name, container)
        return []

    def retry_workflow(
        self,
        namespace: str,
        name: str,
        *,
        restart_successful: bool = False,
        node_field_selector: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> ArgoWorkflowState | None:
        _ = (restart_successful, node_field_selector, parameters)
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
