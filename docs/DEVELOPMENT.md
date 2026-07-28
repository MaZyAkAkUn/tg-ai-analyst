# Development / Розробка

## English

### Repository layout

```text
app/                         FastAPI backend and main static UI
  static/workflow-editor/    committed production editor build
workflow-editor/             React/Vite editor source
tests/                       offline Python tests
scripts/                     repository maintenance checks
docs/                        architecture and operating documentation
run.ps1                      Windows local launcher
```

### Backend workflow

Create the environment and install development dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` includes the runtime requirements and pytest.

Run with reload:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

FastAPI exposes interactive OpenAPI documentation at
<http://127.0.0.1:8000/docs>.

### Frontend workflow

The main UI is plain HTML/CSS/JavaScript under `app/static/`. No frontend build
is required for those files.

The Advanced Workflow Editor is a React/Vite application:

```powershell
Set-Location workflow-editor
npm ci
npm run dev
```

Vite development uses `/workflow-editor/` as its base. The production build:

```powershell
npm run build
```

writes directly to `app/static/workflow-editor/`. Commit source and generated
build changes together so a Python-only checkout serves the current editor.

### Backend design rules

- Put externally validated payloads in `app/models.py`.
- Keep SQL and project scoping in `app/db.py`.
- Keep provider-specific HTTP behavior in `app/openrouter_service.py`.
- Keep Telegram/Telethon lifecycle behavior in `app/telegram_service.py`.
- Prefer deterministic code for filtering, batching, validation, rendering,
  cost calculation, and provenance.
- Preserve typed artifacts and `source_refs` through workflow transformations.
- Do not put a real credential or private Telegram fixture in a test.

### Adding a workflow node

A node requires more than a canvas card:

1. define and validate its config contract;
2. register its input/output payload types and user guide;
3. add the executor behavior;
4. ensure artifact/provenance persistence;
5. expose purpose-specific inspector controls;
6. add compilation and runtime tests;
7. rebuild the editor.

Avoid arbitrary code execution and unrestricted cycles.

### Adding an analysis schema

Each structured analytical type should have:

- a Pydantic contract;
- a registry entry and JSON Schema/OpenRouter response format;
- parser and semantic validator;
- Markdown renderer;
- tests for valid, invalid, and truncated provider output;
- explicit provenance requirements where applicable.

### Database changes

`Database.init()` owns schema initialization and migrations. Changes must remain
safe for an existing local database. Test both a new temporary database and a
database that exercises the migration path. Never develop against a committed
copy of a real `data/messages.sqlite3`.

### Documentation and security gate

Before opening a PR:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\check_secrets.py
Set-Location workflow-editor
npm ci
npm run build
```

Update both English and Ukrainian user-facing documentation when behavior,
configuration, privacy, or setup changes.

---

## Українська

Backend розташований у `app/`, offline-тести — у `tests/`, React/Vite source
Advanced Editor — у `workflow-editor/`, а production build — у
`app/static/workflow-editor/`.

### Backend

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

HTTP payload contracts тримайте в `models.py`, SQL/project scope — у `db.py`,
provider HTTP — в `openrouter_service.py`, Telethon lifecycle — у
`telegram_service.py`. Фільтри, validation, rendering, cost і provenance мають
залишатися детермінованим кодом.

### Advanced Editor

```powershell
cd workflow-editor
npm ci
npm run build
```

Комітьте React source і build разом. Нова node потребує typed ports, validated
config, executor, artifact persistence, inspector UI та tests — недостатньо
лише додати картку на canvas.

### База і схеми

Database migration повинна працювати і для чистої, і для існуючої локальної
бази. Structured schema потребує Pydantic contract, registry/response format,
parser, semantic validator, renderer і provenance tests.

Перед PR запускайте tests, secret scan і frontend build; документацію
оновлюйте одночасно англійською та українською.
