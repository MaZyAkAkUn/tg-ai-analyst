# Testing / Тестування

## English

### Test philosophy

The default suite is offline, deterministic, and safe to run without Telegram
or OpenRouter credentials. A passing unit suite does not prove that a real
Telegram login or paid model request works; those are explicit manual
integration checks.

### Python suite

Install and run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers:

- SQLite initialization, persistence, project isolation, and migrations;
- Telegram identifier/date helpers;
- prompt composition and context options;
- token estimates and context-limit behavior;
- OpenRouter response and cost handling;
- report and corpus exports;
- structured result parsing/rendering;
- workflow compilation, typed nodes, artifacts, findings, comparison, and
  profile contracts;
- the repository secret scanner.

Tests create temporary SQLite files and must clean them up. They must not read
the developer's `data/` directory.

### JavaScript checks

The main UI can be syntax-checked without a browser:

```powershell
node --check app/static/app.js
```

Build the Advanced Editor:

```powershell
Set-Location workflow-editor
npm ci
npm run build
```

The CI workflow also verifies that the committed production build does not
change after a clean build.

### Security check

```powershell
.\.venv\Scripts\python.exe scripts\check_secrets.py
.\.venv\Scripts\python.exe scripts\check_docs.py
```

The script scans files that Git would track or add. It flags common token/key
patterns and forbidden artifacts such as session or SQLite files while never
printing a matched secret value.

`check_docs.py` verifies that Markdown files are valid UTF-8 and that
repository-local links resolve.

### Manual local smoke test

Without making a paid analysis request:

1. start the app;
2. open `/api/health` and expect `{"status":"ok"}`;
3. load the main UI and Advanced Editor;
4. create/switch a disposable project;
5. validate a workflow definition;
6. confirm browser console has no application errors.

### Credentialed integration test

Run only with an authorized test account and non-sensitive chat:

1. configure Telegram and complete QR/2FA;
2. list dialogs and import a small message set;
3. inspect/export the corpus;
4. calculate an analysis preview;
5. use a low-cost model and small output limit for one analysis;
6. verify actual usage/cost and source navigation;
7. log out/remove the test session if the machine is shared.

Never place integration credentials or resulting datasets in test fixtures.

### CI

`.github/workflows/ci.yml` runs on pushes and pull requests:

- secret scan;
- Python 3.11 tests;
- main JavaScript syntax check;
- clean npm install and workflow editor build;
- generated-build consistency check.

---

## Українська

Default suite є offline і не використовує реальний Telegram чи платний
OpenRouter:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
node --check app/static/app.js
.\.venv\Scripts\python.exe scripts\check_secrets.py
.\.venv\Scripts\python.exe scripts\check_docs.py
```

Для editor:

```powershell
cd workflow-editor
npm ci
npm run build
```

Unit-тести покривають SQLite, project isolation, prompts, token/context guards,
OpenRouter responses/cost, exports, structured results, workflows, artifacts,
findings, comparison та secret scanner. Вони не повинні читати `data/`.

Manual smoke перевіряє `/api/health`, обидва UI, project switching і workflow
validation без платного запиту. Credentialed integration робіть тільки з
дозволеним тестовим акаунтом і нечутливим чатом; не додавайте session, dataset
або keys у fixtures.
