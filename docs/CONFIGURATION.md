# Configuration / Конфігурація

## English

### Configuration sources and precedence

At startup, `app/config.py` reads environment variables and optional `.env`
values. During the FastAPI lifespan, settings previously saved through the UI
are loaded from SQLite and take precedence for:

- Telegram API ID/hash;
- OpenRouter API key;
- default model.

Changing `APP_DATA_DIR`, `OPENROUTER_BASE_URL`, or
`OPENROUTER_TRUST_ENV` requires a process restart.

### Environment variables

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `TELEGRAM_API_ID` | for Telegram | empty | Numeric application ID |
| `TELEGRAM_API_HASH` | for Telegram | empty | Telegram application secret |
| `OPENROUTER_API_KEY` | for LLM calls | empty | OpenRouter bearer credential |
| `OPENROUTER_DEFAULT_MODEL` | no | `openai/gpt-oss-120b:nitro` | Initial model |
| `OPENROUTER_BASE_URL` | no | `https://openrouter.ai/api/v1` | OpenRouter-compatible API root |
| `OPENROUTER_TRUST_ENV` | no | `false` | Allow `httpx` to inherit system proxy variables |
| `APP_DATA_DIR` | no | `./data` | SQLite and Telethon session directory |

Copy the template:

```powershell
Copy-Item .env.example .env
```

Never commit the resulting `.env`.

### Persistent UI settings

The Connection page stores service configuration in the application database.
This avoids re-entering credentials after each restart. These values are not
encrypted at rest.

The active project is also persistent. Project-owned records remain isolated,
while the Telegram account/session and service credentials are shared by the
local application instance.

### Local data paths

With the default `APP_DATA_DIR=./data`:

| Artifact | Location |
|---|---|
| SQLite database | `data/messages.sqlite3` |
| Telethon session | files with the `data/telegram` prefix |
| Session journal | created by Telethon/SQLite when required |

Back up this directory only to trusted encrypted storage. A backup contains
messages, results, settings, and potentially an authenticated Telegram session.

### Network behavior

`run.ps1` binds Uvicorn to `127.0.0.1:8000`. This is a security boundary. Do
not change it to `0.0.0.0` unless authentication, authorization, TLS, request
limits, and a deployment threat model have been added.

`OPENROUTER_TRUST_ENV=false` prevents stale or unintended `HTTP_PROXY` and
`HTTPS_PROXY` values from changing OpenRouter connectivity. Set it to `true`
only when the machine intentionally requires those proxy variables.

### Model and token limits

The selected model is resolved against OpenRouter model metadata when
available. The application uses provider context and completion limits to
clamp the request. The configured character limit is an additional corpus
limit, not a replacement for the token-context guard.

### Secret handling

- `.env`, `data/`, sessions, and databases are covered by `.gitignore`.
- `scripts/check_secrets.py` scans Git-eligible files without printing matched
  values.
- Rotate a key immediately if it ever reaches Git history.

---

## Українська

### Джерела налаштувань

На старті `app/config.py` читає environment і `.env`. Після ініціалізації
FastAPI налаштування, збережені через UI у SQLite, мають пріоритет для Telegram
API ID/hash, OpenRouter key і default model.

### Змінні

| Змінна | За замовчуванням | Значення |
|---|---|---|
| `TELEGRAM_API_ID` | порожньо | ID Telegram application |
| `TELEGRAM_API_HASH` | порожньо | секрет Telegram application |
| `OPENROUTER_API_KEY` | порожньо | credential OpenRouter |
| `OPENROUTER_DEFAULT_MODEL` | `openai/gpt-oss-120b:nitro` | початкова модель |
| `OPENROUTER_BASE_URL` | OpenRouter API | API root |
| `OPENROUTER_TRUST_ENV` | `false` | успадкування proxy env |
| `APP_DATA_DIR` | `./data` | база і Telethon session |

Зміна data dir, base URL або proxy policy потребує restart.

### Локальні дані

За замовчуванням база — `data/messages.sqlite3`, а Telethon використовує
префікс `data/telegram`. UI credentials зберігаються в SQLite без encryption at
rest. Backup `data/` містить повідомлення, результати, налаштування і може
містити авторизовану Telegram session.

### Мережа

Launcher слухає лише `127.0.0.1:8000`. Не змінюйте bind на `0.0.0.0` без
authentication, authorization, TLS і threat model.

Перед commit запускайте `python scripts/check_secrets.py`. Якщо ключ потрапив у
Git-історію, його потрібно негайно rotate/revoke — простого видалення рядка
недостатньо.
