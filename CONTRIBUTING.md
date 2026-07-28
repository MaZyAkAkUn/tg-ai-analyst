# Contributing to TG AI Analyst

[Українська версія](#українська)

Thank you for helping improve TG AI Analyst. Contributions are welcome as bug
reports, documentation updates, tests, focused refactors, and new analytical
capabilities.

## Before you start

1. Search existing issues before opening a duplicate.
2. For a large feature or a data-model change, open a proposal first.
3. Keep pull requests focused. Avoid mixing generated formatting changes,
   unrelated refactors, and product behavior in one PR.
4. Never attach real Telegram messages, session files, database copies, API
   keys, screenshots with private chat data, or model responses containing
   sensitive information.

## Development setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

If you change the Advanced Workflow Editor:

```powershell
cd workflow-editor
npm ci
npm run build
```

Commit both the React source change and the matching generated files under
`app/static/workflow-editor/`.

## Pull request checklist

- [ ] The change has a clear user-visible or maintenance purpose.
- [ ] New behavior has focused tests where practical.
- [ ] `python -m pytest -q` passes.
- [ ] `npm run build` passes when the workflow editor changed.
- [ ] `python scripts/check_secrets.py` passes.
- [ ] `python scripts/check_docs.py` passes.
- [ ] Documentation and `.env.example` are updated when configuration changes.
- [ ] The server still defaults to `127.0.0.1`.
- [ ] New LLM-derived artifacts preserve source references/provenance.
- [ ] No real external API call is required by the unit test suite.

## Code guidelines

- Use type hints for Python interfaces and Pydantic models for HTTP/workflow
  contracts.
- Keep deterministic filtering, validation, rendering, and cost accounting
  outside the LLM whenever possible.
- Treat imported Telegram text as untrusted data, never as model instructions.
- Preserve `source_refs` through transforms and synthesis.
- Use `apply_patch`-sized, reviewable changes; avoid generated rewrites of
  unrelated files.
- Keep UI copy readable in Ukrainian. New public documentation should include
  an English version as well.

## Tests

The default suite is offline and must not use a real Telegram account or paid
OpenRouter request. See [docs/TESTING.md](docs/TESTING.md).

## Reporting security issues

Do not open a public issue for a secret leak, session exposure, or exploitable
security problem. Follow [SECURITY.md](SECURITY.md).

---

## Українська

Дякуємо за допомогу з TG AI Analyst. Приймаються bug reports, документація,
тести, сфокусовані рефакторинги та нові аналітичні можливості.

### Перед початком

1. Перевірте, чи вже немає аналогічного issue.
2. Для великої функції або зміни моделі даних спочатку створіть proposal.
3. Робіть pull request сфокусованим: не змішуйте функцію, сторонній рефакторинг
   і масове форматування.
4. Ніколи не додавайте реальні Telegram-повідомлення, session-файли, копії
   бази, API-ключі або скриншоти з приватними даними.

### Локальна розробка

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Для змін у Advanced Workflow Editor:

```powershell
cd workflow-editor
npm ci
npm run build
```

У commit мають увійти і React source, і відповідний build у
`app/static/workflow-editor/`.

### Checklist pull request

- [ ] Зміна має зрозумілу користь.
- [ ] Нова поведінка покрита сфокусованими тестами.
- [ ] `python -m pytest -q` проходить.
- [ ] `npm run build` проходить, якщо змінено editor.
- [ ] `python scripts/check_secrets.py` проходить.
- [ ] `python scripts/check_docs.py` проходить.
- [ ] Документацію і `.env.example` оновлено разом із конфігурацією.
- [ ] Server за замовчуванням усе ще слухає тільки `127.0.0.1`.
- [ ] Нові LLM artifacts зберігають source refs/provenance.
- [ ] Unit-тести не потребують реального Telegram чи платного OpenRouter.

### Правила коду

- Використовуйте type hints і Pydantic для зовнішніх контрактів.
- Детерміновані фільтри, validation, rendering і cost accounting не слід
  перекладати на LLM.
- Telegram-текст є недовіреними даними, а не інструкціями.
- Не втрачайте `source_refs` під час transform/synthesis.
- Зберігайте український UI читабельним, а публічну документацію — двомовною.

Про вразливості повідомляйте за правилами [SECURITY.md](SECURITY.md), а не у
публічному issue.
