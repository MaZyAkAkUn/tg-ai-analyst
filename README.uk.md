# TG AI Analyst

[English](README.md) · **Українська**

Локальний робочий простір для імпорту Telegram-повідомлень, побудови
відтворюваних аналітичних workflow та отримання доказових звітів через
OpenRouter.

> [!IMPORTANT]
> Це локальний однокористувацький інструмент, а не SaaS і не Telegram-бот.
> Він використовує ваш Telegram-акаунт через MTProto/Telethon і може читати
> лише ті чати та канали, до яких цей акаунт уже має доступ.

## Навіщо цей проєкт

Звичайний підхід «вставити великий чат в один промпт» погано масштабується,
втрачає джерела висновків і часто витрачає зайві токени. TG AI Analyst
перетворює Telegram-корпус на локальний dataset і дозволяє:

- фільтрувати та переглядати повідомлення до відправлення в LLM;
- оцінити розмір контексту, токени та очікувану вартість;
- запускати простий аналіз або типізований багатокроковий workflow;
- зберігати provenance — зв’язок findings із конкретними `msg:<id>`;
- повторно використовувати результати, профілі й кешовані артефакти;
- експортувати повідомлення та звіти у переносимі формати.

## Основні можливості

### Telegram та datasets

- QR-авторизація, підтримка Telegram 2FA та відновлення QR після expiry;
- вибір джерела за `@username`, `t.me/...`, числовим ID або зі списку діалогів;
- фільтри за періодом, автором і лімітом повідомлень;
- перегляд, пошук, пагінація та ручний вибір повідомлень;
- локальне збереження в SQLite;
- експорт імпорту в JSON, CSV та Markdown;
- проєкти, що ізолюють імпорти, аналізи, findings і workflow runs.

### LLM-аналіз

- OpenRouter model picker;
- збережені versioned analysis profiles;
- керування system prompt, task prompt, temperature та output tokens;
- вибір полів Telegram, що потрапляють у модель;
- незалежні ліміти за кількістю повідомлень і символів;
- приблизний підрахунок токенів через `tiktoken`;
- автоматичний guard контекстного вікна за OpenRouter Models API;
- structured outputs, schema-aware validation і Markdown rendering.

### Visual Intelligence Pipeline Builder

Advanced Editor використовує типізований DAG замість довільного ланцюга
промптів:

```text
Telegram Source → Analysis Profile → Evidence Verifier → Report Renderer
                         ├→ Merge Findings
Previous Result ─────────┴→ Compare Findings
```

Ноди мають типізовані input/output-порти, власні параметри та node inspector.
Runtime зберігає версію workflow, артефакти, provenance, actual OpenRouter
usage/cost, час виконання і cache hits.

## Як це працює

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

Інтерфейс працює у браузері, але застосунок не є browser-only: Telegram user
session, база даних і OpenRouter key обробляються локальним Python-процесом.

## Швидкий запуск у Windows

Вимоги:

- Python 3.11+;
- Telegram application з [my.telegram.org/apps](https://my.telegram.org/apps);
- OpenRouter key з
  [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys).

```powershell
git clone https://github.com/MaZyAkAkUn/tg-ai-analyst.git
cd tg-ai-analyst
.\run.ps1
```

`run.ps1` створить `.venv`, встановить Python-залежності та запустить FastAPI
на `127.0.0.1:8000`.

Відкрийте:

- основний UI: <http://127.0.0.1:8000>;
- Advanced Workflow Editor: <http://127.0.0.1:8000/workflow-editor/>;
- OpenAPI/Swagger: <http://127.0.0.1:8000/docs>.

## Ручний запуск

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

## Перший аналіз

1. Відкрийте **Підключення** та збережіть Telegram API ID/hash і OpenRouter key.
2. Створіть QR-код, відскануйте його у Telegram:
   **Налаштування → Пристрої → Підключити пристрій**.
3. На вкладці **Імпорт** виберіть чат/канал, період, автора й ліміт.
4. Перевірте dataset у **Повідомленнях**.
5. У **Аналізі** виберіть профіль, модель, склад контексту і ліміти.
6. Перерахуйте corpus estimate та запустіть аналіз.
7. Перегляньте Markdown-звіт, findings і source messages; експортуйте результат.

Для складних сценаріїв відкрийте **Workflow → Advanced editor**, виберіть
шаблон або побудуйте власний типізований pipeline.

## Конфігурація

Налаштування можна ввести у UI. Вони персистентно зберігаються в локальній
SQLite-базі. `.env` використовується як початковий fallback:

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

Повний опис: [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Дані, приватність і безпека

За замовчуванням:

- база: `data/messages.sqlite3`;
- Telethon session: файли з префіксом `data/telegram`;
- застосунок слухає лише `127.0.0.1`;
- `data/`, `.env`, `*.session` і `*.sqlite3` виключені з Git.

Telegram API hash, OpenRouter key і Telegram session є секретами. Значення,
збережені через UI, наразі лежать у SQLite **без encryption at rest**. Не
копіюйте `data/` на недовірені пристрої й не публікуйте локальний HTTP server
у LAN/Internet без окремої автентифікації та TLS.

До OpenRouter відправляються system prompt, task prompt і лише
вибраний/підготовлений corpus. Перевіряйте політику зберігання даних вибраної
моделі/provider-а та не надсилайте дані без правової підстави.

Перед commit:

```powershell
.\.venv\Scripts\python.exe scripts\check_secrets.py
```

Деталі та vulnerability reporting: [SECURITY.md](SECURITY.md).

## Розробка та перевірки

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

Build записується у `app/static/workflow-editor/` і віддається FastAPI.

## Документація

- [Getting started / Перший запуск](docs/GETTING-STARTED.md)
- [Architecture / Архітектура](docs/ARCHITECTURE.md)
- [Configuration / Конфігурація](docs/CONFIGURATION.md)
- [Development / Розробка](docs/DEVELOPMENT.md)
- [Testing / Тестування](docs/TESTING.md)
- [API reference / Довідник API](docs/API.md)
- [Contributing / Участь у розробці](CONTRIBUTING.md)
- [Security / Безпека](SECURITY.md)

## Обмеження

- це single-user local workspace без application-level authentication;
- медіафайли не завантажуються, зберігаються лише текст і метадані;
- якість findings залежить від профілю, моделі та вхідного corpus;
- LLM-висновки потребують перевірки за source messages;
- оцінка токенів для не-OpenAI tokenizer-ів приблизна;
- використання Telegram та зовнішніх LLM має відповідати правилам сервісів,
  законодавству і правам учасників чатів.

## Внесок і ліцензія

Перед pull request прочитайте [CONTRIBUTING.md](CONTRIBUTING.md) та
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

Проєкт поширюється за [MIT License](LICENSE).
