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

> **Current Progress**: API health check, bilingual (EN/ZH) Web entry, and CLI are runnable locally. Docker Compose also provides Taskiq Worker and Scheduler. See [Local Development](dev/README.md) and [Release 1.0.0 Plan](harness/plan/release_1.0.0/README.md).

---

## ✨ Key Features

### 1. Low-Code Templates for General Annotation
CEDAR unifies diverse annotation workflows in a single workbench. Template authors configure input fields, annotation controls, options, validation rules, and layouts, and preview them with real sample data.
- **Text & Intent Classification**: Combine text blocks with single/multi-select controls.
- **Speech Transcription (ASR)**: Combine audio players, time intervals, and transcription boxes.
- **Multi-Turn Tool-Use Dialogue**: Use the built-in **Dialogue** template to edit messages, branches, and tool results on a graph. Full dialogue packages preserve left/right ports, horizontal edges, and branch ordering for lossless export and re-import.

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
See [Local Development & Setup](dev/README.md) for prerequisites and details.

### Production Deployment (Docker Compose)
Docker Compose orchestrates **API**, **Web**, **Worker**, and **Scheduler** (with Scheduler dispatching to RabbitMQ and Worker consuming tasks):
1. Copy [.example_env](.example_env) to `.env` in the repository root and fill in PostgreSQL, object storage (endpoint, region, bucket, credentials), and RabbitMQ settings. *(Leave RabbitMQ empty if running Web and API standalone.)*
2. Start the stack following [Compose Startup & Verification](deploy/README.md).
3. Open `/cli` on the deployed site to download the cross-platform Python CLI client (see [CLI Guide](apps/cli/README.md)).

---

## 🧭 Repository Navigation

| Entry | Description |
| --- | --- |
| [Local Development](dev/README.md) · [Deployment](deploy/README.md) | Hot-reload source setup, service integration, and Compose config |
| [API](apps/api/README.md) · [Web](apps/web/README.md) · [CLI](apps/cli/README.md) | Backend service, browser UI, and command-line client |
| [Worker & Scheduler](apps/api/workers/README.md) | Background jobs, scheduled dispatch, and pipeline verification |
| [Shared Contracts](packages/contracts/README.md) | Cross-process exchange schemas and reference fixtures |
| [Architecture](harness/plan/release_1.0.0/architecture.md) · [Agent Guide](AGENTS.md) | Module responsibilities, engineering conventions, and verification |
