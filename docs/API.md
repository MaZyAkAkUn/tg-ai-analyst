# Local HTTP API / Локальний HTTP API

## English

### General

The API is served by FastAPI on `http://127.0.0.1:8000` by default.

- Swagger UI: `/docs`
- OpenAPI JSON: `/openapi.json`
- health check: `GET /api/health`
- JSON request/response content type unless an export endpoint is used

There is no application authentication. The API is designed for localhost and
must not be exposed to an untrusted network.

Validation errors follow FastAPI/Pydantic conventions. Application/provider
errors use a JSON `detail` field with an appropriate 4xx/5xx status.

### Configuration and Telegram

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/config` | Configuration status, default model, data directory |
| `POST` | `/api/config` | Persist Telegram/OpenRouter settings |
| `GET` | `/api/telegram/status` | Current Telegram authorization state |
| `POST` | `/api/telegram/qr` | Start or renew QR login |
| `POST` | `/api/telegram/2fa` | Complete password-protected login |
| `POST` | `/api/telegram/logout` | Disconnect and remove local session |
| `GET` | `/api/telegram/dialogs` | List dialogs available to the account |

Secret values are accepted by `POST /api/config` but are not returned by
`GET /api/config`.

### Projects

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/projects` | List projects and active project |
| `POST` | `/api/projects` | Create a project |
| `PUT` | `/api/projects/{project_id}` | Update project metadata |
| `POST` | `/api/projects/{project_id}/activate` | Switch active scope |
| `DELETE` | `/api/projects/{project_id}` | Delete an eligible project |

Imports, analyses, findings, workflows, and runs are resolved within the active
project unless an endpoint explicitly uses a stored object ID.

### Imports and messages

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/imports` | Import Telegram messages with filters |
| `GET` | `/api/imports` | List project imports |
| `GET` | `/api/imports/{import_id}` | Get import metadata |
| `DELETE` | `/api/imports/{import_id}` | Delete an import |
| `POST` | `/api/imports/{import_id}/refresh-identity` | Refresh Telegram title/avatar identity |
| `GET` | `/api/imports/{import_id}/messages` | Paginated/searchable message list |
| `GET` | `/api/imports/{import_id}/export` | Export JSON, CSV, or Markdown |

Export responses use `Content-Disposition` attachments.

### OpenRouter and analytical contracts

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/openrouter/models` | Fetch/cache model catalog |
| `GET` | `/api/openrouter/model-limits` | Resolve context/completion limits |
| `GET` | `/api/analysis-schemas` | List typed analytical schemas |
| `GET` | `/api/analysis-options` | UI/runtime analysis options |

Model catalog availability depends on valid OpenRouter credentials and network
access.

### Analysis profiles

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/analysis-profiles` | List built-in and custom profiles |
| `POST` | `/api/analysis-profiles` | Create a custom profile |
| `PUT` | `/api/analysis-profiles/{profile_id}` | Create a new profile version |
| `DELETE` | `/api/analysis-profiles/{profile_id}` | Delete an eligible custom profile |
| `POST` | `/api/analysis-profiles/{profile_id}/duplicate` | Copy a profile |
| `GET` | `/api/analysis-profiles/{profile_id}/versions` | Immutable version history |

Built-in profiles are read-only. Runtime nodes snapshot the exact profile
version they execute.

### Workflows

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/workflow-node-types` | Typed node catalog and guides |
| `POST` | `/api/workflows/validate` | Validate configs, ports, and DAG |
| `GET` | `/api/workflows` | List project workflows/templates |
| `GET` | `/api/workflows/{workflow_id}` | Read one workflow |
| `POST` | `/api/workflows` | Create a workflow |
| `PUT` | `/api/workflows/{workflow_id}` | Update workflow definition |
| `POST` | `/api/workflows/{workflow_id}/duplicate` | Copy workflow |
| `DELETE` | `/api/workflows/{workflow_id}` | Delete an eligible workflow |

### Workflow runs and artifacts

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/workflow-runs/preview` | Preflight messages, tokens, calls, cost |
| `POST` | `/api/workflow-runs` | Start a background run |
| `GET` | `/api/workflow-runs` | Paginated run table |
| `GET` | `/api/workflow-runs/{run_id}` | Run and node status/details |
| `GET` | `/api/workflow-artifacts/{artifact_id}` | Stored typed node artifact |
| `POST` | `/api/workflow-runs/{run_id}/nodes/{node_id}/retry` | Retry from a node using eligible cache |

Estimated cost is preflight metadata. Completed node/run cost is aggregated
from OpenRouter `usage.cost` when the provider response supplies it.

### Simple analyses and findings

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/analyses/preview` | Corpus count/characters/token estimate |
| `POST` | `/api/analyses` | Run and store a simple analysis |
| `GET` | `/api/analyses` | Analysis history |
| `GET` | `/api/analyses/{analysis_id}/export` | Markdown, HTML, or JSON report |
| `GET` | `/api/intelligence-findings/facets` | Available finding filter facets |
| `GET` | `/api/intelligence-findings` | Filtered/paginated findings |
| `GET` | `/api/intelligence-findings/{finding_id}/sources` | Source messages and context |

Use `/openapi.json` as the authoritative machine-readable payload schema.

---

## Українська

API працює на `http://127.0.0.1:8000`; Swagger доступний на `/docs`, а
machine-readable schema — на `/openapi.json`. Application authentication
відсутня, тому API призначений лише для localhost.

Основні групи:

- `/api/config`, `/api/telegram/*` — конфігурація та QR/2FA session;
- `/api/projects` — ізольовані робочі контексти;
- `/api/imports/*` — Telegram imports, messages та exports;
- `/api/analysis-profiles/*`, `/api/analysis-schemas` — profiles/contracts;
- `/api/workflows/*`, `/api/workflow-runs/*`, `/api/workflow-artifacts/*` —
  typed DAG і runtime;
- `/api/analyses/*` — simple analysis, preview та export;
- `/api/intelligence-findings/*` — нормалізовані findings і source messages.

`GET /api/config` не повертає секретні значення. Preflight cost є оцінкою, а
completed workflow cost агрегується з фактичного `usage.cost` OpenRouter, коли
воно присутнє у response.

Актуальні request/response contracts завжди перевіряйте через `/openapi.json`.
