## Summary / Опис

<!-- What changed and why? / Що змінено і навіщо? -->

## Verification / Перевірка

- [ ] `python -m pytest -q`
- [ ] `python scripts/check_secrets.py`
- [ ] `node --check app/static/app.js`
- [ ] `npm run build` when `workflow-editor/` changed

## Safety and data / Безпека та дані

- [ ] No real Telegram messages, sessions, databases, API keys, or private logs
      are included.
- [ ] LLM-derived data keeps source references where required.
- [ ] Configuration and bilingual docs were updated when behavior changed.

## Screenshots

<!-- UI changes only. Redact private Telegram and credential data. -->
