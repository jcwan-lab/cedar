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

**CEDAR** is an open-source platform for AI data annotation, data governance, and model evaluation. Teams use low-code templates to annotate and review samples, publish accepted data as versioned datasets, and run evaluations with **Argo Workflows**. Each result can be traced back to the dataset version and annotation revisions used in that run.

| Letter | Meaning | Platform Capability |
| --- | --- | --- |
| **C** | **Curation** | Import samples, map fields and pre-annotations, and curate qualified data into target datasets |
| **E** | **Evaluation** | Run models against frozen test sets and record predictions, metrics, and per-sample results |
| **D** | **Datasets** | Manage training/test sets and their versions, preserving the exact member manifest of each release |
| **A** | **Annotation** | Define what to label and how to render it via low-code templates, then dispatch annotation and review tasks |
| **R** | **Revisions** | Retain every submission and its provenance so any evaluation result traces back to the exact annotation revision |

> **Latest release** · [CEDAR v1.0.2](releases/1.0.2.md) · [v1.0.3 draft](release.md) · [Local development](dev/README.md)
>
> **Deployment note** — CEDAR has not been validated for commercial use or large-scale production deployments. Evaluate its suitability for your environment before adoption.

---

## 📊 Development Progress & Current Capabilities

**v1.0.2 remains the latest published release.** On `release/1.0.3`, [Navigator](harness/plan/release_1.0.3/README.md) supports guide search, private follow-ups and pinned evaluation diagnostics. With writes explicitly enabled, users can review and confirm creation of a project, dataset or evaluation. Local Chrome tests cover all three steps in one conversation, including an edited preview, a failed validation and receipt recovery. Navigator, writes and model calls default to off. Approved chat requests now go directly to the LLM planner. Local shortcuts run offline or after a failed model attempt. Navigator now limits each tool to its own arguments. Gemini 3.5 Flash-Lite passed all 50 synthetic cases without local fallback in the [twelfth trial](harness/plan/release_1.0.3/gemini-round-12.md), up from 34 in the [eleventh](harness/plan/release_1.0.3/gemini-round-11.md). Creation cases tested form entry only. Text sharing remains limited to isolated fixtures.

### Connecting your local agent

CEDAR v1.0.2 exposes six read-only tools through the Model Context Protocol (MCP) to an agent of your choice running on the same computer. Your local agent manages the model, conversation, and tool calls.

MCP access is limited to data you can already read. Remote connections, data changes, and task reruns through MCP are unsupported. [Start the server and connect a local agent (Codex CLI example, in Chinese)](apps/mcp/local-agent.md)

| Ask your agent to… | MCP tool |
| --- | --- |
| Find workspaces you can access | `list_workspaces` |
| Find evaluation tasks and their latest attempts | `list_workflow_tasks` |
| Check the latest or a specific attempt for missing predictions | `inspect_attempt` |
| Summarize metrics and prediction coverage | `summarize_report` |
| Trace a frozen dataset version to its parent and source revisions | `trace_version` |
| Check comparability and metric changes for two tasks’ latest attempts | `compare_runs` |

[MCP](apps/mcp/README.md) supports stdio and optional loopback Streamable HTTP at `/mcp`. HTTP is off by default. Only `inspect_attempt` is enabled by default. With [built-in OAuth](harness/architecture/oauth.md), you can enable all six tools, sign in through CEDAR and revoke access in **Connected apps**. Each request is subject to the user's existing permissions.

### Version changes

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

[v1.0.2 release notes and upgrade steps](releases/1.0.2.md) · [Database isolation tests](tests/test_mcp_database_isolation.py)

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
| [Releases](releases/README.md) · [v1.0.2](releases/1.0.2.md) | Versioned release notes archive (`releases/<x.y.z>.md`), verification records, and upgrade notes |
| [Local Development](dev/README.md) · [Deployment](deploy/README.md) | Hot-reload source setup, service integration, and Compose config |
| [API](apps/api/README.md) · [Web](apps/web/README.md) · [CLI](apps/cli/README.md) · [MCP](apps/mcp/README.md) | Backend, browser UI, command-line client and MCP server |
| [Worker & Scheduler](apps/api/workers/README.md) | Background jobs, scheduled dispatch, and pipeline verification |
| [Shared Contracts](packages/contracts/README.md) | Cross-process exchange schemas and reference fixtures |
| [Architecture](harness/plan/release_1.0.0/architecture.md) · [Agent Guide](AGENTS.md) | Module responsibilities, engineering conventions, and verification |

## License

CEDAR is licensed under the [Apache License, Version 2.0 (Apache-2.0)](LICENSE).
