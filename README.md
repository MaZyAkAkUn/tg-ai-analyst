# TG AI Analyst

**English** · [Українська](README.uk.md)

A local-first workspace for importing Telegram messages, building reproducible
analysis workflows, and producing evidence-linked reports through OpenRouter.

> [!IMPORTANT]
> This is a local, single-user tool—not a SaaS product or a Telegram bot. It
> uses your Telegram account through MTProto/Telethon and can only read chats
> and channels that account is already allowed to access.

## Why this project exists

The usual “paste a large chat into one prompt” approach does not scale well. It
loses provenance, makes costs hard to predict, and encourages oversized,
unverifiable reports. TG AI Analyst turns a Telegram corpus into a local
dataset and lets you:

- inspect and filter messages before anything is sent to an LLM;
- estimate context size, token count, and expected cost;
- run a simple analysis or a typed, multi-stage workflow;
- preserve provenance from a finding back to concrete `msg:<id>` sources;
- reuse profiles, previous results, and cached node artifacts;
- export messages and reports in portable formats.

## Main capabilities

### Telegram and datasets

- QR authentication, Telegram 2FA, and QR renewal after expiry;
- sources by `@username`, `t.me/...`, numeric ID, or the account dialog list;
- date, author, and message-count filters;
- local SQLite imports with browsing, search, pagination, and manual selection;
- JSON, CSV, and Markdown corpus exports;
- projects that isolate imports, analyses, findings, workflows, and runs.

### LLM analysis

- OpenRouter model picker;
- saved and versioned analysis profiles;
- system prompt, task prompt, temperature, and output-token controls;
- explicit control over which Telegram fields enter the prompt;
- independent message-count and character limits;
- approximate token counting through `tiktoken`;
- context-window guards based on the OpenRouter Models API;
- structured outputs, schema-aware validation, and Markdown rendering.

### Visual Intelligence Pipeline Builder

The Advanced Editor uses a typed DAG instead of an arbitrary prompt chain:

```text
Telegram Source → Analysis Profile → Evidence Verifier → Report Renderer
                         ├→ Merge Findings
Previous Result ─────────┴→ Compare Findings
```

Nodes have typed input/output ports, purpose-specific parameters, and a node
inspector. The runtime stores the workflow version, artifacts, provenance,
actual OpenRouter usage/cost, duration, and cache hits.

## How it works

```text
Browser UI
   │
   ▼
FastAPI ───────────────► OpenRouter
   │                       ▲
   ├── SQLite              │ selected corpus only
   │   projects            │
   │   imports/messages    │
   │   profiles/workflows  │
   │   findings/artifacts  │
   │
   └── Telethon ─────────► Telegram MTProto
```

The interface runs in a browser, but the application is not browser-only. The
Telegram user session, database, and OpenRouter credentials are handled by the
local Python process.

## Quick start on Windows

Requirements:

- Python 3.11+;
- a Telegram application from
  [my.telegram.org/apps](https://my.telegram.org/apps);
- an OpenRouter key from
  [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys).

```powershell
git clone https://github.com/MaZyAkAkUn/tg-ai-analyst.git
cd tg-ai-analyst
.\run.ps1
```

`run.ps1` creates `.venv`, installs the Python dependencies, and starts FastAPI
on `127.0.0.1:8000`.

Open:

- main UI: <http://127.0.0.1:8000>;
- Advanced Workflow Editor: <http://127.0.0.1:8000/workflow-editor/>;
- OpenAPI/Swagger: <http://127.0.0.1:8000/docs>.

## Manual start

### PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Your first analysis

1. Open **Connection** and save the Telegram API ID/hash and OpenRouter key.
2. Create a QR code and scan it in Telegram:
   **Settings → Devices → Link Desktop Device**.
3. In **Import**, select a chat/channel, period, author, and limit.
4. Inspect the dataset in **Messages**.
5. In **Analysis**, choose a profile, model, context fields, and limits.
6. Recalculate the corpus estimate and start the analysis.
7. Review the Markdown report, findings, and source messages; export the result.

For advanced use, open **Workflow → Advanced editor**, choose a template, or
build a typed pipeline of your own.

## Configuration

Settings entered through the UI are persisted in the local SQLite database.
An `.env` file is an initial fallback:

```powershell
Copy-Item .env.example .env
```

```dotenv
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
OPENROUTER_API_KEY=
OPENROUTER_DEFAULT_MODEL=openai/gpt-oss-120b:nitro
OPENROUTER_TRUST_ENV=false
APP_DATA_DIR=./data
```

See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the complete reference.

## Data, privacy, and security

By default:

- the database is `data/messages.sqlite3`;
- Telethon session files use the `data/telegram` prefix;
- the server listens on `127.0.0.1` only;
- `data/`, `.env`, `*.session`, and `*.sqlite3` are excluded from Git.

Telegram API hashes, OpenRouter keys, and Telegram sessions are secrets. Values
saved through the UI currently live in SQLite **without encryption at rest**.
Do not copy `data/` to an untrusted device, and do not expose the local HTTP
server to a LAN or the internet without adding authentication and TLS.

OpenRouter receives the system prompt, task prompt, and only the selected,
prepared corpus. Review the retention policy of the selected model/provider and
do not send data without a lawful basis and appropriate participant consent.

Before every commit:

```powershell
.\.venv\Scripts\python.exe scripts\check_secrets.py
```

See [SECURITY.md](SECURITY.md) for disclosure and incident guidance.

## Development and checks

Python tests:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Advanced Editor:

```powershell
cd workflow-editor
npm ci
npm run build
```

The frontend build is written to `app/static/workflow-editor/` and served by
the same FastAPI process.

## Documentation

- [Getting started](docs/GETTING-STARTED.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Configuration](docs/CONFIGURATION.md)
- [Development](docs/DEVELOPMENT.md)
- [Testing](docs/TESTING.md)
- [API reference](docs/API.md)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)

Each document contains English and Ukrainian sections where practical. The
complete Ukrainian project overview is available in
[README.uk.md](README.uk.md).

## Current limitations

- single-user local workspace with no application-level authentication;
- media files are not downloaded; only text and basic metadata are retained;
- finding quality depends on the selected profile, model, and input corpus;
- LLM conclusions still require verification against source messages;
- token estimates are approximate for models with non-OpenAI tokenizers;
- Telegram and external LLM use must comply with service rules, applicable law,
  and the rights of chat participants.

## Contributing and license

Before opening a pull request, read [CONTRIBUTING.md](CONTRIBUTING.md) and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

Licensed under the [MIT License](LICENSE).
