# Security Policy / Політика безпеки

## English

### Scope

TG AI Analyst is currently a local, single-user application. The supported
version is the latest commit on the default branch. It has no application-level
authentication and must not be exposed to an untrusted network as-is.

### Sensitive local data

The following artifacts must never be committed or shared:

- `.env` and other non-example environment files;
- `data/` and SQLite database copies;
- Telethon `*.session` files and journals;
- Telegram API hashes and OpenRouter keys;
- exports, screenshots, prompts, reports, or logs containing private messages.

Credentials saved through the UI are stored in the local SQLite database
without encryption at rest. Protect the OS account and storage that contain the
workspace.

Before committing, run:

```powershell
.\.venv\Scripts\python.exe scripts\check_secrets.py
```

The repository CI repeats this check. GitHub secret scanning should also be
enabled in the repository settings after publication.

### Reporting a vulnerability

Do not disclose vulnerabilities or leaked credentials in a public issue.
Prefer the repository's **Security → Report a vulnerability** private advisory
flow. If private advisories are not enabled yet, contact the maintainer through
a private channel and include:

- affected version or commit;
- impact and reproduction steps;
- whether real credentials or user data were exposed;
- a minimal proof of concept with all secrets and personal data redacted.

Do not access data that is not yours while testing. Allow maintainers a
reasonable remediation window before public disclosure.

### If a secret was committed

Deleting the line is not enough because Git history retains it:

1. revoke/rotate the credential immediately;
2. log out Telegram sessions if a Telethon session was exposed;
3. remove the secret from the working tree;
4. rewrite repository history with an appropriate tool;
5. force-push only after coordinating with all collaborators;
6. verify the rewritten history and rerun secret scanning.

### Security boundaries

- Telegram content is treated as untrusted prompt data.
- Markdown output is rendered through the application's controlled renderer.
- Only a selected corpus is transmitted to OpenRouter.
- The default launcher binds to `127.0.0.1`.
- Model output is not proof; source messages remain the verification boundary.

## Українська

### Межі підтримки

TG AI Analyst наразі є локальним однокористувацьким застосунком. Підтримується
остання версія default branch. У застосунку немає власної автентифікації, тому
його не можна виставляти у недовірену мережу без додаткового захисту.

### Чутливі локальні дані

Не комітьте і не передавайте:

- `.env` та інші env-файли, крім безпечного прикладу;
- `data/` і копії SQLite;
- Telethon `*.session` та journal-файли;
- Telegram API hash і OpenRouter key;
- експорти, скриншоти, промпти, звіти або логи з приватними повідомленнями.

Збережені через UI ключі лежать у локальній SQLite без encryption at rest.
Захищайте обліковий запис ОС і диск, де розташований workspace.

Перед commit запускайте:

```powershell
.\.venv\Scripts\python.exe scripts\check_secrets.py
```

Після публікації також увімкніть GitHub secret scanning у налаштуваннях
репозиторію.

### Повідомлення про вразливість

Не створюйте публічний issue. Використайте **Security → Report a vulnerability**
або приватний канал зв’язку з maintainer-ом. Вкажіть commit/version, вплив,
кроки відтворення та повністю приховайте реальні ключі й персональні дані.

### Якщо секрет потрапив у commit

1. Негайно відкличте або замініть credential.
2. Для Telethon session завершіть відповідні Telegram-сеанси.
3. Видаліть секрет із робочої копії.
4. Очистьте всю Git-історію, а не лише останній commit.
5. Узгодьте force-push з учасниками.
6. Повторіть повний secret scan.
