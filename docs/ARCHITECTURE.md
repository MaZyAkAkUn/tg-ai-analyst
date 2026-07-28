# Architecture / Архітектура

## English

### System shape

TG AI Analyst is a local modular monolith. One FastAPI process serves the
static UI, owns the SQLite connection layer, communicates with Telegram through
Telethon, and sends selected analysis requests to OpenRouter.

```mermaid
flowchart LR
    UI["Browser UI"] --> API["FastAPI app"]
    Editor["React Flow editor"] --> API
    API --> DB[("SQLite")]
    API --> TG["Telethon / Telegram MTProto"]
    API --> OR["OpenRouter API"]
    API --> Static["Static assets and exports"]
```

There is no browser-to-Telegram or browser-to-OpenRouter connection. Secrets
remain on the Python side, although persisted credentials are currently stored
unencrypted in SQLite.

### Main modules

| Module | Responsibility |
|---|---|
| `app/main.py` | FastAPI composition root, HTTP endpoints, lifecycle, static UI |
| `app/config.py` | Environment-backed startup settings and local paths |
| `app/db.py` | SQLite schema, migrations, persistence, project scoping |
| `app/telegram_service.py` | Telethon session, QR/2FA login, dialogs, imports |
| `app/openrouter_service.py` | Models API, chat completions, limits, usage/cost |
| `app/prompting.py` | Deterministic corpus formatting and context selection |
| `app/token_estimation.py` | `tiktoken` estimate with fallback |
| `app/structured_results.py` | Schema registry, parsing, semantic validation |
| `app/workflow_engine.py` | Typed DAG compilation, execution, caching, artifacts |
| `app/reporting.py` | Analysis export formats |
| `app/markdown_rendering.py` | Controlled Markdown-to-HTML rendering |
| `app/static/` | Main browser application and built workflow editor |
| `workflow-editor/` | React/Vite source for the Advanced Editor |

### Data flow: Telegram import

```text
QR/2FA → persistent Telethon session
      → resolve dialog or source identifier
      → iterate messages with requested filters
      → normalize text and Telegram metadata
      → persist import + messages under active project
      → browse/search/export locally
```

Media binaries are not downloaded. The database retains message text, media
type, and selected metadata.

### Data flow: simple analysis

```text
Analysis profile + runtime options
      → select project-scoped import/messages
      → apply message and character limits
      → render only enabled Telegram fields
      → estimate tokens and enforce model context limits
      → OpenRouter chat completion
      → parse/validate structured output when requested
      → store result, usage, cost, HTML and findings
```

OpenRouter model metadata is used to derive the available context and maximum
completion budget. Token counts are still estimates when the provider model
does not use an OpenAI-compatible tokenizer.

### Data flow: workflow runtime

Workflow definitions are versioned JSON graphs. Before execution, the compiler:

1. validates node configurations;
2. validates typed input/output connections;
3. rejects cycles;
4. constructs a DAG execution order;
5. snapshots referenced profile versions.

Each node run stores status, timing, metrics, errors, cache information, and a
typed artifact. Downstream artifacts preserve source references where their
schema supports provenance. Independent branches may run separately before
merge/synthesis nodes.

### Storage model

The SQLite database contains, conceptually:

- runtime settings and active project;
- projects;
- Telegram imports and normalized messages;
- analysis profiles and immutable profile versions;
- simple analyses;
- workflow definitions, workflow runs, node runs, and artifacts;
- normalized intelligence findings and their source references;
- node cache entries.

Project-owned records are scoped to the active project at the API/persistence
layer. Runtime credentials and the Telegram account session remain
application-wide local settings.

### Trust boundaries

- **Browser → FastAPI:** trusted local UI, but there is no user authentication.
- **Telegram → corpus:** untrusted source text; it must never become a system
  instruction.
- **FastAPI → OpenRouter:** deliberate data egress containing selected corpus
  and prompts.
- **LLM → artifact:** untrusted generated output, parsed and validated before
  structured use.
- **SQLite/session files:** high-value local data protected by filesystem and
  OS account controls, not application encryption.

### Deliberate constraints

- local single-user runtime;
- SQLite rather than distributed storage;
- no arbitrary JavaScript workflow nodes;
- no unrestricted graph cycles;
- no automatic media download;
- no claim that LLM output is verified truth;
- no supported public-network deployment without additional security work.

---

## Українська

TG AI Analyst — локальний модульний моноліт. Один FastAPI-процес віддає UI,
працює з SQLite, підключається до Telegram через Telethon і надсилає вибраний
corpus до OpenRouter. Браузер не отримує Telegram session або API keys напряму.

### Основні компоненти

- `app/main.py` — composition root і HTTP API;
- `app/db.py` — схема, міграції, persistence та project scope;
- `app/telegram_service.py` — QR/2FA, Telethon session, діалоги й імпорт;
- `app/openrouter_service.py` — models/chat API, context limits, usage і cost;
- `app/prompting.py` — детерміноване формування corpus;
- `app/structured_results.py` — schema registry та semantic validators;
- `app/workflow_engine.py` — typed DAG, runtime, cache та artifacts;
- `app/static/` — основний UI і production build editor-а;
- `workflow-editor/` — React/Vite source Advanced Editor.

### Потік імпорту

Після QR/2FA Telethon session зберігається локально. Джерело резолвиться за
діалогом/ідентифікатором, повідомлення нормалізуються та записуються разом з
імпортом у межах активного проєкту. Медіабінарники не завантажуються.

### Потік аналізу

Профіль і runtime options визначають поля контексту та ліміти. Застосунок
оцінює токени, враховує OpenRouter context window, надсилає підготовлений
corpus, парсить structured output і зберігає result, usage, cost та findings.

### Workflow runtime

Workflow — versioned JSON DAG. До запуску перевіряються node configs, типи
портів і відсутність циклів. Кожна node зберігає status, timing, metrics,
cache-hit і typed artifact. Provenance передається downstream через
`source_refs`.

### Межі довіри

- Telegram-текст — недовірені дані, не інструкції.
- Відправлення в OpenRouter — явний data egress.
- LLM output — недовірений результат до parsing/validation.
- SQLite і session-файли захищає ОС, а не encryption застосунку.
- HTTP UI не має application authentication і призначений для localhost.
