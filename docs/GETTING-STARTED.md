# Getting Started / Перший запуск

## English

### 1. Prerequisites

- Python 3.11 or newer;
- Git;
- a Telegram user account;
- Telegram `api_id` and `api_hash` from
  [my.telegram.org/apps](https://my.telegram.org/apps);
- an OpenRouter API key;
- Node.js/npm only when changing the Advanced Editor source.

Use only Telegram chats you are authorized to access and analyze.

### 2. Install

#### Windows convenience launcher

```powershell
git clone <repository-url>
cd tg-ai-analyst
.\run.ps1
```

The script creates `.venv` if needed, installs `requirements.txt`, and starts
the app on <http://127.0.0.1:8000>.

#### Manual installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Linux/macOS uses the same commands with `python3` and
`source .venv/bin/activate`.

### 3. Configure services

Open **Connection** in the application:

1. enter Telegram API ID and API hash;
2. enter the OpenRouter key;
3. keep or change the default model;
4. save the settings.

The UI persists these values in local SQLite. An `.env` file is optional and
acts as a startup fallback:

```powershell
Copy-Item .env.example .env
```

Do not commit `.env`.

### 4. Sign in to Telegram

1. Click **Create QR code**.
2. In Telegram open **Settings → Devices → Link Desktop Device**.
3. Scan the QR.
4. If prompted, enter the Telegram 2FA password in the local UI.

The resulting Telethon session is equivalent to a logged-in device. Protect
the `data/` directory.

### 5. Create a project

Use the project switcher in the top bar. A project is an isolated working
context for imports, analyses, findings, workflows, and runs. Telegram
credentials and the account session are local application-wide settings.

Suggested examples:

- `OSINT Ukraine`;
- `Work chats`;
- `Research archive`.

### 6. Import messages

Open **Import** and choose a dialog or enter a Telegram source. Configure:

- maximum messages;
- optional date range;
- optional author/user filter.

After import, use **Messages** to search, paginate, inspect metadata, select
specific messages, and export the dataset.

### 7. Run analysis

In **Analysis**:

1. select the import;
2. select an analysis profile;
3. select an OpenRouter model;
4. review prompts and result format;
5. enable only the Telegram fields the model needs;
6. configure message and/or character limits;
7. recalculate the corpus estimate;
8. start the analysis.

The result is rendered as Markdown. Use report sections, raw Markdown, copy,
Markdown/HTML/JSON export, findings, and source-message navigation.

### 8. Build a workflow

Open **Workflow** and then **Advanced editor**. Start from a template or drag
nodes from the palette. Connect only compatible typed ports, configure node
parameters, validate, inspect preflight cost, and run.

The run table links to a node inspector with each node's input/output metrics,
duration, errors, cost, cache status, and stored artifact.

### Troubleshooting

- **Telegram not configured:** save both API ID and API hash.
- **QR expired:** request a new QR code.
- **2FA required:** enter the Telegram cloud password locally.
- **OpenRouter connection failed:** verify the key and network; set
  `OPENROUTER_TRUST_ENV=true` only when a system proxy is intentionally used.
- **Corpus does not fit:** reduce output tokens, message count, fields, or
  character limit; consider a chunked workflow.
- **Frontend changes are missing:** rebuild `workflow-editor` and hard-refresh.

---

## Українська

### 1. Вимоги

Потрібні Python 3.11+, Git, Telegram user account, `api_id`/`api_hash` з
[my.telegram.org/apps](https://my.telegram.org/apps) та OpenRouter API key.
Node.js потрібен лише для розробки Advanced Editor.

### 2. Встановлення

```powershell
git clone <repository-url>
cd tg-ai-analyst
.\run.ps1
```

Або вручну:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Відкрийте <http://127.0.0.1:8000>.

### 3. Налаштування й вхід

У **Підключенні** введіть Telegram API ID/hash та OpenRouter key. Збережіть
налаштування, створіть QR і відскануйте його через
**Telegram → Налаштування → Пристрої → Підключити пристрій**. За потреби введіть
2FA password локально.

Telethon session є еквівалентом авторизованого пристрою — захищайте `data/`.

### 4. Робочий процес

1. Створіть або виберіть проєкт.
2. У **Імпорті** виберіть джерело, період, автора й ліміт.
3. Перевірте dataset у **Повідомленнях**.
4. У **Аналізі** виберіть profile/model/поля/ліміти.
5. Перерахуйте corpus estimate й запустіть.
6. Перевірте findings за source messages та експортуйте звіт.

Для складного процесу відкрийте **Workflow → Advanced editor**, зберіть typed
DAG, виконайте validation/preflight і після запуску перегляньте node inspector.

### Типові проблеми

- QR expired — створіть новий.
- Потрібна 2FA — введіть Telegram cloud password.
- Corpus не влазить — зменште output tokens, повідомлення, поля або символи.
- OpenRouter не підключається — перевірте key/мережу; proxy вмикайте лише через
  `OPENROUTER_TRUST_ENV=true`.
- Зміни editor не видно — виконайте `npm run build` і hard refresh.
