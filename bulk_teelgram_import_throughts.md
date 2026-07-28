Так, **масово витягувати історію повідомлень через клієнтський Telegram API можна**. Жорсткого ліміту на кшталт «не більше 10 000 повідомлень на день» Telegram публічно не встановлює. Але є кілька важливих обмежень.

Для історії використовується MTProto-метод `messages.getHistory`. Він повертає повідомлення порціями й підтримує пагінацію через `offset_id`, `offset_date`, `min_id`, `max_id`. Метод доступний саме користувацьким акаунтам, не звичайним ботам. ([Telegram][1])

Головний нюанс: Telegram має **динамічні rate limits**. Точні значення не документовані й можуть залежати від:

* конкретного методу;
* акаунта та його віку;
* частоти запитів;
* кількості чатів;
* паралельності;
* IP та датацентру;
* того, чи ти постійно резолвиш usernames;
* звичайна це сесія чи export/takeout session.

При перевищенні Telegram повертає:

```text
FLOOD_WAIT_X
```

де `X` — скільки секунд треба почекати. Іноді це 10–60 секунд, іноді кілька хвилин, а при агресивному скрапінгу може прилетіти кілька годин. ([Telegram][2])

### Скільки повідомлень можна брати за один запит

У raw API є параметр `limit`, але сервер усе одно має власний максимум порції. На практиці бібліотеки на кшталт Telethon самі розбивають запит на батчі та перегортають історію.

Тобто ти можеш написати:

```python
async for message in client.iter_messages(chat, limit=None):
    ...
```

і Telethon послідовно витягне всю доступну історію, поки не дійде до початку чату або не отримає `FloodWaitError`. ([Telethon Documentation][3])

Для одного великого каналу з сотнями тисяч чи навіть мільйонами постів це цілком робочий сценарій. Просто не миттєвий.

### Яку швидкість закладати

Для нормального production-збирача я б орієнтувався не на максимальну швидкість, а приблизно на:

```text
1 запит історії раз на 1–3 секунди на акаунт
```

І починав би навіть консервативніше:

```python
async for message in client.iter_messages(
    chat,
    limit=None,
    wait_time=1
):
    ...
```

Telethon історично використовував затримки при великих обсягах саме через flood limits. Але це не гарантований Telegram-ліміт — лише нормальна безпечна стартова конфігурація.

Якщо батч містить умовно близько 100 повідомлень, це дає порядок:

```text
~2 000–6 000 повідомлень за хвилину
~120 000–360 000 повідомлень за годину
```

Це дуже приблизна верхня оцінка для простих текстових повідомлень. На практиці швидкість може бути меншою через `FloodWait`, резолвінг чатів, мережу, медіа та перемикання між каналами.

### Для масового архівування є Takeout API

Telegram окремо має **Takeout API** для експорту даних акаунта. Через нього можна експортувати історію приватних чатів, груп, мегагруп, каналів і файлів. ([Telegram][4])

Telethon підтримує це приблизно так:

```python
from telethon import TelegramClient
from telethon.errors import FloodWaitError

async with TelegramClient("session", api_id, api_hash) as client:
    try:
        async with client.takeout(
            chats=True,
            megagroups=True,
            channels=True,
            files=False,
        ) as takeout:
            async for message in takeout.iter_messages(
                chat,
                limit=None,
                wait_time=0,
            ):
                print(message.id, message.date, message.text)

    except FloodWaitError as e:
        print(f"Wait {e.seconds} seconds")
```

Для частини запитів takeout-сесія має м’якші flood limits, тому це кращий варіант для первинного великого backfill. ([Telethon Documentation][5])

Але Telegram іноді не дозволяє миттєво створити takeout session і повертає `TakeoutInitDelayError`. Особливо коли акаунт нещодавно увійшов з нового пристрою або IP. Тоді треба почекати вказаний сервером час.

### Що найчастіше викликає бан або великий FloodWait

Не саме читання історії, а погана архітектура:

```text
resolveUsername → getHistory → resolveUsername → getHistory
```

для кожного каналу і кожної ітерації.

`contacts.resolveUsername` має відчутний окремий flood limit. Тому після першого резолву треба зберігати:

```text
channel_id
access_hash
peer_type
username
```

і надалі використовувати `InputPeerChannel`, а не щоразу передавати `@username`.

Також не варто запускати 20 паралельних `iter_messages` на одному акаунті. Telegram обмежує паралельні основні сесії та може інвалідувати дубльований auth key через `AUTH_KEY_DUPLICATED`. ([Telegram][2])

### Для твоєї OSINT-платформи я б зробив так

Первинний збір:

```text
Account
  └── Takeout session
       └── Channel queue
            └── один активний getHistory worker
```

Зберігати checkpoint:

```json
{
  "channel_id": 123456789,
  "access_hash": 987654321,
  "oldest_message_id": 44120,
  "newest_message_id": 98211,
  "backfill_complete": false,
  "retry_after": null
}
```

Після завершення backfill не треба постійно перечитувати історію. Тримай MTProto-сесію підключеною та отримуй нові повідомлення через updates/event handler:

```python
from telethon import events

@client.on(events.NewMessage(chats=tracked_channels))
async def handler(event):
    await save_message(event.message)
```

А при reconnect використовуй різницю оновлень або невеликий догін через `min_id=last_saved_message_id`.

Таким чином:

```text
великий getHistory → лише один раз;
поточні повідомлення → через updates;
перевірка пропусків → короткий incremental getHistory.
```

Мій висновок: **один нормальний Telegram-акаунт легко може обслуговувати десятки або сотні каналів для realtime-моніторингу**. Обмеження починають боліти переважно під час первинного backfill тисяч великих каналів. Там уже потрібні черга, checkpoints, автоматичне опрацювання `FLOOD_WAIT` і, можливо, кілька незалежних акаунтів — але не для обходу блокувань, а для розподілу легітимного навантаження.

[1]: https://core.telegram.org/method/messages.getHistory?utm_source=chatgpt.com "messages.getHistory"
[2]: https://core.telegram.org/api/errors?utm_source=chatgpt.com "Error handling"
[3]: https://docs.telethon.dev/en/stable/basic/quick-start.html?utm_source=chatgpt.com "Quick-Start — Telethon 1.44.0 documentation"
[4]: https://core.telegram.org/method/account.finishTakeoutSession?utm_source=chatgpt.com "account.finishTakeoutSession"
[5]: https://docs.telethon.dev/_/downloads/en/stable/pdf/?utm_source=chatgpt.com "Telethon Documentation"
> **Status:** research and implementation notes. Limits and provider behavior
> may change over time; verify external claims before relying on them. See
> [README.md](README.md) and [docs/](docs/) for current project documentation.
