# CEDAR

**Curate and version datasets. Evaluate models reproducibly.**

CEDAR stands for *Curation and Evaluation of Datasets with Annotation Revisions*. The design connects template-driven annotation, immutable dataset versions, training exports and evaluations that record the model and Runner version.

## Run locally

Install Python 3.12, uv, Node.js 22.12+ and npm. From the repository root, start the API:

```sh
uv sync --locked
uv run uvicorn cedar_api.main:app --app-dir apps/api --reload --port 8000
```

In a second terminal, start the web app:

```sh
cd apps/web
npm ci
npm run dev
```

Open the local URL printed by Vite. The development server proxies `/api` to port 8000. The startup screen shows the API connection status and switches between English and Simplified Chinese. Inspect the API at [Swagger UI](http://127.0.0.1:8000/docs) or call `GET /api/health`. This is a liveness check for the API process.

## Repository layout

| Path | Purpose |
| --- | --- |
| `apps/api/` | FastAPI entry point and typed HTTP endpoints |
| `apps/web/` | React and TypeScript web client |
| `workers/` | Planned background processing and Argo reconciliation |
| `packages/contracts/` | Ownership of shared API and artifact contracts |
| `deploy/` | Planned development infrastructure |
| `agent/plan/release_1.0.0/` | Domain specifications, acceptance criteria, dialogue fixture and layout options |

The current scaffold runs without a database or cluster. Templates, task claiming, dataset releases and Argo evaluation are planned milestones. Start with the [release plan](agent/plan/release_1.0.0/README.md) or the [coding agent guide](agent.md).

## Checks

```sh
uv run pytest
npm --prefix apps/web run build
```
