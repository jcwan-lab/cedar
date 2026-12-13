#!/usr/bin/env python3
"""Idempotent CEDAR local demo data initializer across all platform modules.

Creates (or safely reuses if already present):
1. Platform admin + Workspace (`demo-lab`) + demo annotator & reviewer
2. Published ASR Quickstart Template (audio + transcript)
3. 3-stage Project & Batch (Annotate -> Review -> Acceptance) with real playable WAV audio
4. Dataset folders (`ASR-Quickstart / Training & Testset`), Training v1->v2, Testset v1, CSV Export
5. Branching Argo DAG Runner (`prepare -> [predict-a, predict-b] -> score`) & Model (`Whisper-Demo-v3`)
6. Completed Argo Evaluation Run with WER metrics & per-sample predictions
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import math
import os
from pathlib import Path
import struct
import sys
import urllib.error
import urllib.request
import wave

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PINNED_ASR_IMAGE = f"registry.example.com/cedar/asr-eval@sha256:{'a' * 64}"


def synthesize_wav(freq_hz: float, duration_sec: float = 0.7, sample_rate: int = 16000) -> bytes:
    """Synthesize a pleasant 2-tone PCM WAV clip so users can play audio directly in the workbench."""
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_sec)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            t = i / sample_rate
            f = freq_hz if t < duration_sec * 0.5 else freq_hz * 1.25
            env = min(1.0, t / 0.03) * min(1.0, (duration_sec - t) / 0.08)
            val = int(13500 * env * math.sin(2 * math.pi * f * t))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class ApiClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        allow_status: tuple[int, ...] = (200, 201),
    ) -> tuple[int, dict | list | None]:
        hdrs = dict(headers or {})
        data = content
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                parsed = json.loads(raw.decode("utf-8")) if raw else None
                return resp.status, parsed
        except urllib.error.HTTPError as err:
            raw = err.read()
            if err.code in allow_status:
                parsed = json.loads(raw.decode("utf-8")) if raw else None
                return err.code, parsed
            raise RuntimeError(
                f"{method} {path} failed with HTTP {err.code}: {raw.decode('utf-8', 'replace')}"
            ) from err

    def login(self, username: str, password: str) -> dict[str, str]:
        _, data = self.request(
            "POST",
            "/api/auth/login",
            body={"username": username, "password": password, "client_type": "cli"},
        )
        assert isinstance(data, dict)
        return {"Authorization": f"Bearer {data['access_token']}"}


def ensure_platform_admin(username: str, password: str) -> None:
    """Bootstrap platform admin directly in DB if no admin exists yet (idempotent)."""
    from apps.api.core.errors import CedarError
    from apps.api.db.session import get_session_factory
    from apps.api.services.access import bootstrap_platform_admin

    session = get_session_factory()()
    try:
        try:
            bootstrap_platform_admin(session, username, password)
            print(f"[1/6] Access: bootstrapped platform admin '{username}'")
        except CedarError:
            print(f"[1/6] Access: platform admin already initialized (reusing '{username}')")
    finally:
        session.close()


def ensure_user_in_workspace(
    api: ApiClient,
    admin_h: dict[str, str],
    ws_id: str,
    existing_users: dict[str, dict],
    username: str,
    password: str,
) -> tuple[str, dict[str, str]]:
    if username in existing_users:
        uid = existing_users[username]["id"]
    else:
        _, created = api.request(
            "POST",
            "/api/admin/users",
            body={"username": username, "password": password},
            headers=admin_h,
        )
        assert isinstance(created, dict)
        uid = created["id"]
    api.request(
        "PUT",
        f"/api/workspaces/{ws_id}/members",
        body={"user_id": uid, "is_workspace_admin": False},
        headers=admin_h,
    )
    api.request(
        "PUT",
        f"/api/workspaces/{ws_id}/members/{uid}/modules",
        body={"modules": ["projects", "templates", "datasets", "exports", "evaluations", "runners"]},
        headers=admin_h,
    )
    return uid, api.login(username, password)


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize idempotent CEDAR demo data across all modules.")
    parser.add_argument("--api-base", default=os.environ.get("CEDAR_API_BASE", "http://127.0.0.1:8000"))
    parser.add_argument("--admin-user", default=os.environ.get("CEDAR_ADMIN_USER", "admin"))
    parser.add_argument("--admin-password", default=os.environ.get("CEDAR_ADMIN_PASSWORD", "AdminPass123!"))
    parser.add_argument("--workspace-slug", default="demo-lab")
    parser.add_argument("--workspace-name", default="CEDAR Demo Lab")
    args = parser.parse_args()

    api = ApiClient(args.api_base)

    # 0. Health check
    try:
        status_code, _ = api.request("GET", "/api/health")
        if status_code != 200:
            raise RuntimeError(f"Unexpected health status {status_code}")
    except Exception as exc:
        print(f"ERROR: CEDAR API is not reachable at {args.api_base}. Start it first with `./dev/start.sh`.")
        print(f"Details: {exc}")
        sys.exit(1)

    # 1. Admin, Workspace & Demo Users
    ensure_platform_admin(args.admin_user, args.admin_password)
    admin_h = api.login(args.admin_user, args.admin_password)

    _, ws_list = api.request("GET", "/api/admin/workspaces", headers=admin_h)
    assert isinstance(ws_list, list)
    ws = next((w for w in ws_list if w["slug"] == args.workspace_slug), None)
    if ws is None:
        _, ws = api.request(
            "POST",
            "/api/admin/workspaces",
            body={"slug": args.workspace_slug, "name": args.workspace_name},
            headers=admin_h,
        )
        assert isinstance(ws, dict)
        print(f"      Workspace created: {ws['name']} ({ws['slug']})")
    else:
        print(f"      Workspace reused:  {ws['name']} ({ws['slug']})")
    ws_id = ws["id"]

    _, all_users_list = api.request("GET", "/api/admin/users", headers=admin_h)
    assert isinstance(all_users_list, list)
    users_by_name = {u["username"]: u for u in all_users_list}
    admin_uid = users_by_name[args.admin_user]["id"]

    api.request(
        "PUT",
        f"/api/workspaces/{ws_id}/members",
        body={"user_id": admin_uid, "is_workspace_admin": True},
        headers=admin_h,
    )
    ann_id, ann_h = ensure_user_in_workspace(api, admin_h, ws_id, users_by_name, "demo_annotator", "DemoAnn123!")
    rev_id, rev_h = ensure_user_in_workspace(api, admin_h, ws_id, users_by_name, "demo_reviewer", "DemoRev123!")

    # 2. Template: ASR Quickstart Template
    tpl_name = "ASR Quickstart Template"
    _, existing_tpls = api.request("GET", f"/api/workspaces/{ws_id}/templates", headers=admin_h)
    assert isinstance(existing_tpls, list)
    tpl = next((t for t in existing_tpls if t["name"] == tpl_name), None)
    if tpl is None:
        _, tpl = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/templates",
            body={
                "name": tpl_name,
                "description": "Quickstart speech transcription template (playable audio + transcript)",
                "input_schema": {
                    "type": "object",
                    "required": ["audio"],
                    "properties": {"audio": {"type": "object"}},
                },
                "annotation_schema": {
                    "type": "object",
                    "required": ["transcript"],
                    "properties": {"transcript": {"type": "string"}},
                },
                "ui_schema": {
                    "items": [
                        {"key": "audio_player", "component": "audio", "field": "input.audio", "label": "Audio"},
                        {"key": "transcript_box", "component": "text", "field": "annotation.transcript", "label": "Transcript"},
                    ]
                },
            },
            headers=admin_h,
        )
        assert isinstance(tpl, dict)
        tpl_ver_id = tpl["versions"][0]["id"]
        api.request("POST", f"/api/workspaces/{ws_id}/templates/{tpl['id']}/versions/{tpl_ver_id}/publish", headers=admin_h)
        print(f"[2/6] Template: created & published '{tpl_name}'")
    else:
        tpl_ver_id = tpl["versions"][0]["id"]
        print(f"[2/6] Template: reused '{tpl_name}'")
    tpl_id = tpl["id"]

    # 3A. Project 1 (Completed Provenance Source): `ASR Corpus Curation (Completed)`
    #     All samples finish Annotate -> Review -> Acceptance (with 1 return->rework cycle)
    #     so Datasets & Lineage have a clean, immutable completed upstream project.
    proj_done_name = "ASR Corpus Curation (Completed)"
    _, existing_projs = api.request("GET", f"/api/workspaces/{ws_id}/projects", headers=admin_h)
    assert isinstance(existing_projs, list)
    proj_done = next((p for p in existing_projs if p["name"] == proj_done_name), None)
    if proj_done is None:
        _, proj_done = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/projects",
            body={"name": proj_done_name, "description": "Completed 3-stage ASR project feeding Datasets & Lineage"},
            headers=admin_h,
        )
        assert isinstance(proj_done, dict)
    proj_done_id = proj_done["id"]

    for uid, role in [
        (ann_id, "annotator"),
        (rev_id, "reviewer"),
        (admin_uid, "annotator"),
        (admin_uid, "reviewer"),
    ]:
        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/projects/{proj_done_id}/roles/members",
            body={"user_id": uid, "role": role},
            headers=admin_h,
        )

    batch_done_name = "Corpus-Batch-01"
    _, existing_batches = api.request("GET", f"/api/workspaces/{ws_id}/projects/{proj_done_id}/batches", headers=admin_h)
    assert isinstance(existing_batches, list)
    batch_done = next((b for b in existing_batches if b["name"] == batch_done_name), None)

    accepted_rev_by_key: dict[str, str] = {}
    if batch_done is None:
        _, batch_done = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/projects/{proj_done_id}/batches",
            body={"name": batch_done_name, "template_version_id": tpl_ver_id},
            headers=admin_h,
        )
        assert isinstance(batch_done, dict)
        bid = batch_done["id"]
        _, steps = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/batches/{bid}/steps",
            body={
                "steps": [
                    {"name": "Transcribe", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "QA Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": False},
                    {"name": "Final Acceptance", "kind": "acceptance", "allowed_role": "reviewer", "allow_self_review": False},
                ]
            },
            headers=admin_h,
        )
        assert isinstance(steps, list)
        step_ann, step_rev, step_acc = steps[0]["id"], steps[1]["id"], steps[2]["id"]

        audio_specs = [
            ("qs_train_01.wav", 440.0),
            ("qs_train_02.wav", 523.25),
            ("qs_test_01.wav", 587.33),
        ]
        media_assets: dict[str, dict[str, str]] = {}
        for fname, freq in audio_specs:
            _, meta = api.request(
                "PUT",
                f"/api/workspaces/{ws_id}/storage/objects/quickstart/corpus/{fname}",
                content=synthesize_wav(freq),
                headers={**admin_h, "Content-Type": "audio/wav"},
            )
            assert isinstance(meta, dict)
            media_assets[fname] = {
                "filename": fname,
                "storage_key": meta["storage_key"],
                "sha256": meta["sha256"],
            }

        csv_rows = (
            "audio_filename,text\n"
            "qs_train_01.wav,welcome to cedar quickstart workspace\n"
            "qs_train_02.wav,dataset versions preserve exact lineage\n"
            "qs_test_01.wav,evaluate whisper with argo workflows\n"
        )
        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/batches/{bid}/import-preannotations",
            body={
                "file_format": "csv",
                "content": csv_rows,
                "sample_key_field": "audio_filename",
                "input_mapping": {"audio": {"source": "audio_filename", "op": "bind_media"}},
                "annotation_mapping": {"transcript": "text"},
                "media_assets": media_assets,
                "preview_only": False,
            },
            headers=admin_h,
        )

        # Complete all 3 corpus samples through Annotate -> Review -> Acceptance (with 1 return->rework!)
        for i in range(3):
            _, c_resp = api.request(
                "POST",
                f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                body={"step_id": step_ann, "idempotency_key": f"qs-ann-c-{i}"},
                headers=ann_h,
            )
            att = c_resp["attempts"][0]  # type: ignore[index]
            payload = dict(att["input_revision_payload"] or {"transcript": "ok"})
            if i == 0:
                api.request(
                    "POST",
                    f"/api/workspaces/{ws_id}/attempts/{att['id']}/submit",
                    body={"lease_generation": att["lease_generation"], "idempotency_key": "qs-ann-s-0a", "payload": {"transcript": "welcome to cedr quickstart"}},
                    headers=ann_h,
                )
                _, r0 = api.request(
                    "POST",
                    f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                    body={"step_id": step_rev, "idempotency_key": "qs-rev-c-0a"},
                    headers=rev_h,
                )
                r0_att = r0["attempts"][0]  # type: ignore[index]
                api.request(
                    "POST",
                    f"/api/workspaces/{ws_id}/attempts/{r0_att['id']}/review",
                    body={
                        "approved": False,
                        "return_to_step_id": step_ann,
                        "return_reason": "Fix spelling of cedar",
                        "lease_generation": r0_att["lease_generation"],
                        "idempotency_key": "qs-rev-ret-0a",
                    },
                    headers=rev_h,
                )
                _, c_re = api.request(
                    "POST",
                    f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                    body={"step_id": step_ann, "idempotency_key": "qs-ann-c-0b"},
                    headers=ann_h,
                )
                att = c_re["attempts"][0]  # type: ignore[index]
                payload = dict(att["input_revision_payload"] or {"transcript": "welcome to cedar quickstart workspace"})
                if att["stable_sample_key"] == "qs_train_01.wav":
                    payload = {"transcript": "welcome to cedar quickstart workspace"}

            api.request(
                "POST",
                f"/api/workspaces/{ws_id}/attempts/{att['id']}/submit",
                body={"lease_generation": att["lease_generation"], "idempotency_key": f"qs-ann-s-{i}", "payload": payload},
                headers=ann_h,
            )
            _, r_resp = api.request(
                "POST",
                f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                body={"step_id": step_rev, "idempotency_key": f"qs-rev-c-{i}"},
                headers=rev_h,
            )
            r_att = r_resp["attempts"][0]  # type: ignore[index]
            api.request(
                "POST",
                f"/api/workspaces/{ws_id}/attempts/{r_att['id']}/review",
                body={"approved": True, "lease_generation": r_att["lease_generation"], "idempotency_key": f"qs-rev-ap-{i}"},
                headers=rev_h,
            )
            _, acc_resp = api.request(
                "POST",
                f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                body={"step_id": step_acc, "idempotency_key": f"qs-acc-c-{i}"},
                headers=rev_h,
            )
            acc_att = acc_resp["attempts"][0]  # type: ignore[index]
            api.request(
                "POST",
                f"/api/workspaces/{ws_id}/attempts/{acc_att['id']}/review",
                body={"approved": True, "lease_generation": acc_att["lease_generation"], "idempotency_key": f"qs-acc-ap-{i}"},
                headers=rev_h,
            )
            accepted_rev_by_key[acc_att["stable_sample_key"]] = acc_att["input_revision_id"]

        print(f"[3/6] Project 1 (Provenance): created '{proj_done_name}' (3/3 completed)")
    else:
        print(f"[3/6] Project 1 (Provenance): reused '{proj_done_name}'")

    # 3B. Project 2 (Interactive Sandbox): `ASR Live Labeling Sandbox`
    #     Dedicated active project with items waiting in Annotate, Review, and Acceptance
    #     so users can try listening, editing, saving drafts, and approving in My Tasks!
    proj_live_name = "ASR Live Labeling Sandbox"
    proj_live = next((p for p in existing_projs if p["name"] == proj_live_name), None)
    if proj_live is None:
        _, proj_live = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/projects",
            body={"name": proj_live_name, "description": "Hands-on sandbox project with live Annotate / Review / Acceptance queues"},
            headers=admin_h,
        )
        assert isinstance(proj_live, dict)
    proj_live_id = proj_live["id"]

    for uid, role in [
        (ann_id, "annotator"),
        (rev_id, "reviewer"),
        (admin_uid, "annotator"),
        (admin_uid, "reviewer"),
    ]:
        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/projects/{proj_live_id}/roles/members",
            body={"user_id": uid, "role": role},
            headers=admin_h,
        )

    batch_live_name = "Sandbox-Batch-01"
    _, live_batches = api.request("GET", f"/api/workspaces/{ws_id}/projects/{proj_live_id}/batches", headers=admin_h)
    assert isinstance(live_batches, list)
    batch_live = next((b for b in live_batches if b["name"] == batch_live_name), None)
    if batch_live is None:
        _, batch_live = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/projects/{proj_live_id}/batches",
            body={"name": batch_live_name, "template_version_id": tpl_ver_id},
            headers=admin_h,
        )
        assert isinstance(batch_live, dict)
        lbid = batch_live["id"]
        _, lsteps = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/batches/{lbid}/steps",
            body={
                "steps": [
                    {"name": "Transcribe", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "QA Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": False},
                    {"name": "Final Acceptance", "kind": "acceptance", "allowed_role": "reviewer", "allow_self_review": False},
                ]
            },
            headers=admin_h,
        )
        assert isinstance(lsteps, list)
        l_ann, l_rev = lsteps[0]["id"], lsteps[1]["id"]

        live_assets: dict[str, dict[str, str]] = {}
        for fname, freq in [
            ("sandbox_acc_01.wav", 493.88),
            ("sandbox_rev_02.wav", 554.37),
            ("sandbox_ann_03.wav", 659.25),
            ("sandbox_ann_04.wav", 783.99),
        ]:
            _, meta = api.request(
                "PUT",
                f"/api/workspaces/{ws_id}/storage/objects/quickstart/sandbox/{fname}",
                content=synthesize_wav(freq),
                headers={**admin_h, "Content-Type": "audio/wav"},
            )
            assert isinstance(meta, dict)
            live_assets[fname] = {"filename": fname, "storage_key": meta["storage_key"], "sha256": meta["sha256"]}

        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/batches/{lbid}/import-preannotations",
            body={
                "file_format": "csv",
                "content": (
                    "audio_filename,text\n"
                    "sandbox_acc_01.wav,ready in final acceptance queue\n"
                    "sandbox_rev_02.wav,ready in qa review queue\n"
                    "sandbox_ann_03.wav,click play above to listen and edit this pre-annotation\n"
                    "sandbox_ann_04.wav,try saving a draft and returning to my tasks\n"
                ),
                "sample_key_field": "audio_filename",
                "input_mapping": {"audio": {"source": "audio_filename", "op": "bind_media"}},
                "annotation_mapping": {"transcript": "text"},
                "media_assets": live_assets,
                "preview_only": False,
            },
            headers=admin_h,
        )
        # Advance item 1 -> Acceptance (ready), item 2 -> Review (ready), leave items 3 & 4 in Annotate (ready)!
        for i in range(2):
            _, c = api.request(
                "POST",
                f"/api/workspaces/{ws_id}/batches/{lbid}/claims/next",
                body={"step_id": l_ann, "idempotency_key": f"sb-ann-c-{i}"},
                headers=ann_h,
            )
            att = c["attempts"][0]  # type: ignore[index]
            api.request(
                "POST",
                f"/api/workspaces/{ws_id}/attempts/{att['id']}/submit",
                body={"lease_generation": att["lease_generation"], "idempotency_key": f"sb-ann-s-{i}", "payload": att["input_revision_payload"]},
                headers=ann_h,
            )
        _, rv = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/batches/{lbid}/claims/next",
            body={"step_id": l_rev, "idempotency_key": "sb-rev-c-0"},
            headers=rev_h,
        )
        rv_att = rv["attempts"][0]  # type: ignore[index]
        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/attempts/{rv_att['id']}/review",
            body={"approved": True, "lease_generation": rv_att["lease_generation"], "idempotency_key": "sb-rev-ap-0"},
            headers=rev_h,
        )
        print(f"      Project 2 (Sandbox):    created '{proj_live_name}' (2 Annotate, 1 Review, 1 Acceptance ready)")
    else:
        print(f"      Project 2 (Sandbox):    reused '{proj_live_name}'")

    # 4. Datasets (ASR-Quickstart -> Training v1->v2 & Testset v1) + Training CSV Export
    _, folders = api.request("GET", f"/api/workspaces/{ws_id}/dataset-folders", headers=admin_h)
    assert isinstance(folders, list)
    f_root = next((f for f in folders if f["name"] == "ASR-Quickstart" and f["parent_id"] is None), None)
    if f_root is None:
        _, f_root = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/dataset-folders",
            body={"name": "ASR-Quickstart", "template_id": tpl_id},
            headers=admin_h,
        )
        assert isinstance(f_root, dict)
    f_train = next((f for f in folders if f["name"] == "Training" and f["parent_id"] == f_root["id"]), None)
    if f_train is None:
        _, f_train = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/dataset-folders",
            body={"name": "Training", "parent_id": f_root["id"], "template_id": tpl_id},
            headers=admin_h,
        )
        assert isinstance(f_train, dict)
    f_test = next((f for f in folders if f["name"] == "Testset" and f["parent_id"] == f_root["id"]), None)
    if f_test is None:
        _, f_test = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/dataset-folders",
            body={"name": "Testset", "parent_id": f_root["id"], "template_id": tpl_id},
            headers=admin_h,
        )
        assert isinstance(f_test, dict)

    _, ds_page = api.request("GET", f"/api/workspaces/{ws_id}/datasets?limit=100", headers=admin_h)
    assert isinstance(ds_page, dict)
    existing_ds = ds_page["items"]
    ds_train = next((d for d in existing_ds if d["name"] == "ASR Quickstart Training"), None)
    ds_test = next((d for d in existing_ds if d["name"] == "ASR Quickstart Testset"), None)

    test_v1_id: str | None = None
    if ds_train is None and accepted_rev_by_key:
        _, ds_train = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets",
            body={"folder_id": f_train["id"], "template_id": tpl_id, "name": "ASR Quickstart Training", "description": "Training pool (v1 -> v2)"},
            headers=admin_h,
        )
        assert isinstance(ds_train, dict)
        _, ds_test = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets",
            body={"folder_id": f_test["id"], "template_id": tpl_id, "name": "ASR Quickstart Testset", "description": "Frozen testset for Argo eval"},
            headers=admin_h,
        )
        assert isinstance(ds_test, dict)

        rev_list = list(accepted_rev_by_key.values())
        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            body={"accepted_revision_ids": [rev_list[0]], "idempotency_key": "qs-reg-train-v1"},
            headers=admin_h,
        )
        _, tr_v1 = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/versions",
            body={"purpose": "train", "split_batch_id": "qs-split-v1"},
            headers=admin_h,
        )
        assert isinstance(tr_v1, dict)

        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            body={"accepted_revision_ids": [rev_list[1]], "idempotency_key": "qs-reg-train-v2"},
            headers=admin_h,
        )
        _, tr_v2 = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/versions",
            body={"purpose": "train", "parent_version_id": tr_v1["id"], "split_batch_id": "qs-split-v2"},
            headers=admin_h,
        )
        assert isinstance(tr_v2, dict)

        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/regress",
            body={"accepted_revision_ids": [rev_list[2]], "idempotency_key": "qs-reg-test-v1"},
            headers=admin_h,
        )
        _, te_v1 = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/versions",
            body={"purpose": "test", "split_batch_id": "qs-split-v2"},
            headers=admin_h,
        )
        assert isinstance(te_v1, dict)
        test_v1_id = te_v1["id"]

        api.request(
            "POST",
            f"/api/workspaces/{ws_id}/exports",
            body={
                "dataset_version_id": tr_v2["id"],
                "recipe_name": "Quickstart-Train-Manifest-CSV",
                "export_format": "csv",
                "field_mapping": {
                    "audio_filename": "input.audio.filename",
                    "text": "annotation.transcript",
                    "audio_sha256": "input.audio.sha256",
                },
            },
            headers=admin_h,
        )
        print("[4/6] Datasets: created Training (v1 -> v2) + Testset (v1) + CSV Training Export")
    else:
        _, all_vers = api.request("GET", f"/api/workspaces/{ws_id}/datasets/versions?purpose=test", headers=admin_h)
        assert isinstance(all_vers, list)
        match_v = next((v for v in all_vers if v["dataset_name"] == "ASR Quickstart Testset"), None)
        test_v1_id = match_v["id"] if match_v else None
        print("[4/6] Datasets: reused 'ASR Quickstart Training' & 'ASR Quickstart Testset'")

    # 5. Runner (with Fan-out / Fan-in Branching Argo DAG!) & Model
    runner_name = "ASR Branching WER Runner"
    _, existing_runners = api.request("GET", f"/api/workspaces/{ws_id}/runners", headers=admin_h)
    assert isinstance(existing_runners, list)
    runner = next((r for r in existing_runners if r["name"] == runner_name), None)
    if runner is None:
        _, runner = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/runners",
            body={"name": runner_name, "description": "Fan-out / Fan-in Argo DAG (prepare -> [predict-a, predict-b] -> score)"},
            headers=admin_h,
        )
        assert isinstance(runner, dict)
        _, rv = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions",
            body={
                "template_id": tpl_id,
                "namespace": "cedar-eval",
                "workflow_template_name": "cedar-asr-branching-wer-v1",
                "workflow_template_spec": {
                    "apiVersion": "argoproj.io/v1alpha1",
                    "kind": "WorkflowTemplate",
                    "metadata": {"name": "cedar-asr-branching-wer-v1"},
                    "spec": {
                        "entrypoint": "dag",
                        "arguments": {"parameters": [{"name": "run_manifest_uri"}, {"name": "output_prefix"}]},
                        "templates": [
                            {
                                "name": "dag",
                                "dag": {
                                    "tasks": [
                                        {"name": "prepare", "template": "prepare"},
                                        {"name": "predict-a", "template": "predict-a", "dependencies": ["prepare"]},
                                        {"name": "predict-b", "template": "predict-b", "dependencies": ["prepare"]},
                                        {"name": "score", "template": "score", "dependencies": ["predict-a", "predict-b"]},
                                    ]
                                },
                            },
                            {"name": "prepare", "container": {"image": PINNED_ASR_IMAGE, "command": ["python", "-m", "prepare"]}},
                            {"name": "predict-a", "container": {"image": PINNED_ASR_IMAGE, "command": ["python", "-m", "predict", "--branch", "a"]}},
                            {"name": "predict-b", "container": {"image": PINNED_ASR_IMAGE, "command": ["python", "-m", "predict", "--branch", "b"]}},
                            {"name": "score", "container": {"image": PINNED_ASR_IMAGE, "command": ["python", "-m", "score"]}},
                        ],
                    },
                },
                "resource_preset": {"cpu": "2", "memory": "4Gi", "gpu": 0},
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string", "enum": ["en", "zh"]},
                        "beam_size": {"type": "integer"},
                    },
                },
            },
            headers=admin_h,
        )
        assert isinstance(rv, dict)
        api.request("POST", f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions/{rv['id']}/publish", headers=admin_h)
        rv_id = rv["id"]
        print(f"[5/6] Runner:  created & published '{runner_name}' v1 (branching DAG)")
    else:
        rv_id = runner["versions"][0]["id"]
        print(f"[5/6] Runner:  reused '{runner_name}'")

    model_name = "Whisper-Demo-v3"
    _, existing_models = api.request("GET", f"/api/workspaces/{ws_id}/models", headers=admin_h)
    assert isinstance(existing_models, list)
    model = next((m for m in existing_models if m["name"] == model_name), None)
    if model is None:
        _, model = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/models",
            body={"name": model_name, "description": "Quickstart ASR candidate model"},
            headers=admin_h,
        )
        assert isinstance(model, dict)
        _, mv = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            body={"version_label": "v3.0", "source_type": "managed_service", "endpoint_version": "whisper-demo-2026"},
            headers=admin_h,
        )
        assert isinstance(mv, dict)
        mv_id = mv["id"]
        print(f"      Model:   created '{model_name}' v3.0")
    else:
        mv_id = model["versions"][0]["id"]
        print(f"      Model:   reused '{model_name}'")

    # 6. Evaluation Run (and dispatch outbox so report & WER metrics are immediately ready!)
    _, existing_runs = api.request("GET", f"/api/workspaces/{ws_id}/evaluations", headers=admin_h)
    assert isinstance(existing_runs, list)
    has_qs_run = any(
        (r.get("request_snapshot") or {}).get("dataset_name") == "ASR Quickstart Testset"
        for r in existing_runs
    )
    if not has_qs_run and test_v1_id:
        _, run = api.request(
            "POST",
            f"/api/workspaces/{ws_id}/evaluations",
            body={
                "dataset_version_id": test_v1_id,
                "runner_version_id": rv_id,
                "model_version_id": mv_id,
                "inputs": {"language": "en", "beam_size": 5},
            },
            headers=admin_h,
        )
        assert isinstance(run, dict)
        from apps.api.workers.scheduled.maintenance import dispatch_pending_outbox_task

        asyncio.run(dispatch_pending_outbox_task())
        print(f"[6/6] Eval:    created & completed Argo evaluation run ({run['id']})")
    else:
        print("[6/6] Eval:    reused existing quickstart evaluation run")

    print("\n=== CEDAR Quickstart Demo Ready ===")
    print("Web UI:   http://127.0.0.1:5173/")
    print(f"Login:    {args.admin_user} / {args.admin_password}")
    print("Members:  demo_annotator / DemoAnn123!  |  demo_reviewer / DemoRev123!")
    print("Explore:  My Tasks -> Projects -> Templates -> Datasets (Lineage) -> Runners (View DAG) -> Evaluations")


if __name__ == "__main__":
    main()
