<p align="center">
  <img src="assets/cedar-logo.svg" width="120" alt="CEDAR Logo" />
</p>

<h1 align="center">CEDAR</h1>

<p align="center">
  <strong>C</strong>uration and <strong>E</strong>valuation of <strong>D</strong>atasets with <strong>A</strong>nnotation <strong>R</strong>evisions
</p>

<p align="center">
  English | <a href="README_zh.md">简体中文</a>
</p>

---

**CEDAR** is an open-source, low-code platform for general-purpose data annotation, dataset versioning, and model evaluation. Teams can configure annotation templates, publish reviewed results into traceable dataset versions, and run customizable model evaluation pipelines via **Argo Workflows**.

| Letter | Meaning | Platform Capability |
| --- | --- | --- |
| **C** | **Curation** | Import samples, map fields and pre-annotations, and curate qualified data into target datasets |
| **E** | **Evaluation** | Run models against frozen test sets and record predictions, metrics, and per-sample results |
| **D** | **Datasets** | Manage training/test sets and their versions, preserving the exact member manifest of each release |
| **A** | **Annotation** | Define what to label and how to render it via low-code templates, then dispatch annotation and review tasks |
| **R** | **Revisions** | Retain every submission and its provenance so any evaluation result traces back to the exact annotation revision |

> **Current branch** — [1.0.2 development preview](release.md) · [Development plan](harness/plan/release_1.0.2/README.md) · [Stable release 1.0.1](releases/1.0.1.md) · [Local development](dev/README.md)
>
> **Disclaimer**: This repository is an independent personal project and has **not** been battle-tested in commercial or production environments. Please evaluate and use it at your own discretion.

---

## 📊 Development Progress & Current Capabilities

**1.0.2 adds local MCP support.** OAuth and tool queries now use the same application database. [Isolation tests](tests/test_mcp_database_isolation.py) verify that users with the same ID in two databases see only their own workspaces. The stable release is [1.0.1](releases/1.0.1.md). [Start the server and connect a local agent (Codex CLI example, Chinese)](apps/mcp/local-agent.md).

Your own agent runs on the same computer and connects directly to CEDAR. It manages the conversation, chooses the model and calls tools. CEDAR provides authorized, read-only access. There is no built-in project agent, remote MCP access or tool for editing data or rerunning tasks.

| Ask your agent to… | MCP tool |
| --- | --- |
| Find workspaces you can access | `list_workspaces` |
| Find evaluation tasks and their latest attempts | `list_workflow_tasks` |
| Check the latest or a specific attempt for missing predictions | `inspect_attempt` |
| Summarize metrics and prediction coverage | `summarize_report` |
| Trace a frozen dataset version to its parent and source revisions | `trace_version` |
| Check comparability and metric changes for two tasks’ latest attempts | `compare_runs` |

[MCP](apps/mcp/README.md) supports stdio and optional loopback Streamable HTTP at `/mcp`. HTTP is off by default. Only `inspect_attempt` is enabled by default. With [built-in OAuth](harness/architecture/oauth.md), you can enable all six tools, sign in through CEDAR and revoke access in **Connected apps**. Each request is subject to the user's existing permissions.

[Workflow tasks and attempts](harness/architecture/runner.md) preserve evaluation IDs, history and REST compatibility. General tasks support storage only. Upgrade a local database through `d102_workflow_tasks` and `d103_oauth` and build the Web app before using the consent page.

In CEDAR 1.0.1, an eligible reviewer must accept each edited reference answer before it can enter a new dataset version. Frozen samples, exports, and evaluation inputs use the answer accepted for that version. This release also adds annotation autosave and retry, paginated sample lists, historical template rendering, and per-sample evaluation comparisons. [1.0.1 release notes](releases/1.0.1.md)

### ✅ Ready to Use Today (Verified End-to-End)

| Module | What You Can Do Right Now | Interfaces |
| --- | --- | --- |
| **Access & Multi-Workspace ACL** | Bootstrap platform admin, create/switch workspaces, manage workspace members & per-module visibility toggles, enforce Web Cookie+CSRF & CLI Bearer auth, and immediately revoke sessions on deactivation/password reset. | Web · API · CLI |
| **Low-Code Template Designer** | Drag-and-drop template canvas (audio, multi-audio, text, single/multi-choice, number, boolean, image, and built-in **Dialogue Graph**), live sample validation preview, and immutable version publishing (`v1`, `v2`, …). | Web · API · CLI |
| **3-Stage Annotation Workflow (`My Tasks` & `Projects`)** | Project-grouped **My Tasks** queue with per-step progress bars across **Annotate → Review → Acceptance**; concurrent claim leases (`SKIP LOCKED`), return-for-rework revision chains, server-side versioned drafts, inline `<audio>` playback, active time tracking, and direct accepted batch export. | Web · API · CLI |
| **Dialogue Graph Editor** | Visual multi-turn branching & tool-use dialogue graph editor with lossless round-trip export/re-import (`cedar-exchange-v1` + standard OpenAI JSONL). | Web · API · CLI |
| **Datasets, Versioning & Lineage** | Folder tree with inherited ACLs & sibling isolation; CSV/JSONL pre-annotation import (with multi-audio `split` + local S3 media binding); same-template data regression; 3-layer SHA-256 content hashing; immutable `train` / `test` versions with `v1 → v2` derivation & split-overlap guards; **cross-module Lineage viewer**; reverse-mapped CSV/JSONL training exports with signed download URLs. | Web · API · CLI |
| **Argo Runners, Models & Evaluations** | Full-page visual **Argo DAG Designer** (supporting arbitrary fan-out branching & fan-in merging, cycle prevention, pinned `@sha256` digests, and dynamic parameter schemas); pinned Model Registry; evaluation runs bound to frozen test versions (`v1`), real-time WebSocket Argo DAG viewer, per-sample WER/metrics drill-down, and bilingual (EN/ZH) report export. | Web · API · CLI |
| **Background Jobs & Async Exports** | PostgreSQL outbox + Taskiq Worker/Scheduler, unified real-time async job timeline (`/jobs/ws` + toast alerts), async ZIP exports with optional media attachments (Project Download/Migrate & Dataset Version), and idempotent demo seeding via [`seed-demo-data`](.agents/skills/seed-demo-data/SKILL.md). | API · Worker · Web · CLI |

### 🚧 In Progress / Planned Next

- [ ] **Kubernetes / Helm Production Manifests**: Turnkey Helm charts for connecting external Argo Workflows clusters (`CEDAR_ARGO_MODE=http`, HTTP client & `WorkflowTemplate` sync already implemented) and external S3/MinIO object storage (`S3ObjectStorage` AWS SigV4 backend already implemented).
- [ ] **Enterprise OIDC / SSO Integration**: External identity provider integration beyond built-in Argon2id accounts and one-time invite / password-reset tokens.
- [ ] **Large-Scale Performance Benchmarks**: Automated browser stress tests for large branching dialogue graphs and high-volume batch imports.
- [ ] **Extended Evaluation Metrics & Custom Scorers**: Additional built-in scorer templates beyond ASR WER and Dialogue benchmarks.

---

## ✨ Key Features

### 1. Rich Annotation Modalities & Low-Code Template Builder
CEDAR unifies diverse AI data annotation workflows in a single extensible workbench—without writing frontend code for each new task. Through the **Low-Code Visual Template Designer**, template authors drag-and-drop input components (`audio`, `multi-audio`, `text`, `image`, `JSON`) and annotation controls (`textarea`, `single/multi-choice`, `number`, `boolean`, `interval`), configure validation rules and layouts, preview live UI rendering against real sample payloads, and publish immutable template versions (`v1`, `v2`, …) with breaking-change detection:

- **Speech Transcription & Audio QA (ASR)**: Inline HTML5 audio playback (single or multi-channel), transcription boxes, speaker/noise tags, active time tracking, auto-renewing claim leases, and server-side draft recovery.
- **Multi-Turn Branching & Tool-Use Dialogue (LLM / Agent)**: Built-in **Tree-Node Dialogue Graph Canvas** for authoring multi-turn conversations, parallel response branches, system prompts, LLM tool calls (`tool_calls`), per-node training loss masks, and branch ordering—with lossless round-trip export/re-import (`cedar-exchange-v1` & OpenAI JSONL).
- **Text, Classification, SFT & Preference Labeling**: Combine structured context/prompt blocks with single/multi-select labels, numeric rubrics, safety flags, and free-form assistant responses for LLM SFT, RLHF, or general NLP tasks.
- **Multimodal & Custom Extensibility**: Compose image, multi-audio, and structured metadata cards freely; every template version binds cleanly to Folders, Datasets, and compatible Evaluation Runners.

#### Dialogue Tree Graph Annotation Canvas
*Visual multi-turn branching & tool-use dialogue authoring with minimap, branch ordering, tool-call badges, and per-node Edit Panel (supports concurrent row-lock & optimistic CAS draft saving).*

<p align="center">
  <img src="assets/screenshot-dialogue-canvas.png" width="100%" alt="CEDAR Dialogue Tree Graph Annotation Canvas" />
</p>

#### ASR Speech Transcription Workbench
*Inline audio playback, auto-renewing task lease, active time tracking, and structured transcription editing.*

<p align="center">
  <img src="assets/screenshot-asr-annotation.png" width="100%" alt="CEDAR ASR Speech Transcription Workbench" />
</p>

👉 See [Template & Data Contract](harness/plan/release_1.0.0/data.md) and [Annotation Exchange & Pre-annotation](harness/plan/release_1.0.0/annotation-exchange.md).

### 2. From Annotation Projects to Reusable Datasets
Projects organize samples into batches with pinned template versions and annotation/review steps. Once approved, data leads curate specific revisions into same-template datasets (**data regression**). Publishing a version freezes the sample manifest and revision pointers—even if a transcription is edited later, previously published test sets still read the exact reference answer from that release.
- **Training Sets**: Record dataset versions, field mappings, export formats, and registered training recipes without interfering with algorithm engineers' personal training workflows.
- **Test Sets**: Feed directly into evaluation pipelines. Reports link exact versions of the test set, model, and evaluation recipe, allowing drill-down from summary metrics to individual samples.

👉 See [Dataset Versioning Design](harness/plan/release_1.0.0/version-hash.md).

### 3. Argo-Native Model Evaluation via Runners
CEDAR encapsulates reusable, versioned evaluation recipes as **Runners** using Argo `WorkflowTemplate`s. Maintainers define data preparation, model inference, and scoring steps—including images, CPU/GPU resources, dependencies, and output schemas. Evaluators simply pick a compatible test set version, model version, and Runner, fill in parameters, and run.

👉 See [Runner & Evaluation Design](harness/plan/release_1.0.0/evaluation.md).

### 4. Agent-Friendly CLI for Large-Scale Data Management
Beyond the traditional Web UI and HTTP API, CEDAR provides a zero-dependency, cross-platform **CLI** (structured JSON on `stdout`, diagnostics on `stderr`, and standard exit codes). It pairs naturally with a user's **local Agent** to handle **non-annotation** workflows at scale:
- **Leverage the Agent's reading & synthesis capability**: Query samples, annotation revisions, dataset manifests, and evaluation outputs via CLI so a local Agent can quickly inspect, summarize, triage, and spot anomalies across massive datasets.
- **Automate bulk data management**: Offload repetitive operations—such as batch filtering, version verification, dataset curation, exports, and evaluation checks—to the Agent, keeping humans focused on high-value labeling and review in the Web UI.

👉 See [CLI Guide](apps/cli/README.md).

---

## 🚀 Quick Start

### Local Source Development
Start the API and Web UI with hot-reload in one terminal:
```bash
./dev/start.sh
```
To also start the background Taskiq Worker and Scheduler:
```bash
./dev/start.sh --with-jobs
```
Run `./dev/test.sh` for backend tests with a temporary local PostgreSQL instance. See [Local Development & Setup](dev/README.md) for prerequisites and details.

### Initialize Demo Data (Project Skill)
After starting the local stack, populate every module (2 sample Projects — one completed for Dataset Lineage and one live sandbox for hands-on labeling, Templates, Datasets `v1 → v2`, a branching Argo DAG Runner, Model, and a completed Evaluation Run) using the built-in [`seed-demo-data`](.agents/skills/seed-demo-data/SKILL.md) skill:
```bash
.venv/bin/python .agents/skills/seed-demo-data/scripts/seed_demo.py
```
*(Idempotent—safe to re-run without duplicates. Default login: `admin` / `AdminPass123!` at `http://127.0.0.1:5173/`.)*

### Production Deployment (Docker Compose)
Docker Compose orchestrates **API**, **Web**, **Worker**, and **Scheduler** (with Scheduler dispatching to RabbitMQ and Worker consuming tasks):
1. Copy [.example_env](.example_env) to `.env` in the repository root and fill in PostgreSQL, object storage (endpoint, region, bucket, credentials), and RabbitMQ settings. *(Leave RabbitMQ empty if running Web and API standalone.)*
2. Start the stack following [Compose Startup & Verification](deploy/README.md).
3. Open `/cli` on the deployed site to download the cross-platform Python CLI client (see [CLI Guide](apps/cli/README.md)).

---

## 🧭 Repository Navigation

| Entry | Description |
| --- | --- |
| [Releases](releases/README.md) · [v1.0.1](releases/1.0.1.md) | Versioned release notes archive (`releases/<x.y.z>.md`), verification records, and upgrade notes |
| [Local Development](dev/README.md) · [Deployment](deploy/README.md) | Hot-reload source setup, service integration, and Compose config |
| [API](apps/api/README.md) · [Web](apps/web/README.md) · [CLI](apps/cli/README.md) · [MCP](apps/mcp/README.md) | Backend, browser UI, command-line client and MCP server |
| [Worker & Scheduler](apps/api/workers/README.md) | Background jobs, scheduled dispatch, and pipeline verification |
| [Shared Contracts](packages/contracts/README.md) | Cross-process exchange schemas and reference fixtures |
| [Architecture](harness/plan/release_1.0.0/architecture.md) · [Agent Guide](AGENTS.md) | Module responsibilities, engineering conventions, and verification |

## License

CEDAR is licensed under the [Apache License, Version 2.0 (Apache-2.0)](LICENSE).
