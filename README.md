# Практическая работа № 3. Вариант 9

Сервис асинхронно преобразует JPEG в однокадровый GIF. HTTP API ставит
задание в очередь SQLite. Отдельный worker последовательно запускает
файловую CLI-утилиту и сохраняет результат или ошибку.

## Установка и запуск

Требуется Python 3.11+. Из корня репозитория:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
```

Сборка пакета: `python -m pip wheel . --no-deps -w dist`.

Запустите сервер и worker в двух терминалах с активированным окружением:

```text
run.bat server --config config.toml
run.bat worker --config config.toml
```

Linux/macOS используют `python -m practice3` вместо `run.bat`.
Команда `worker --once` обрабатывает один снимок очереди и завершается.
Команда `convert input.jpg output.gif` отдельно запускает конвертер.

## Конфигурация

| Ключ | Назначение |
| --- | --- |
| `database` | Файл SQLite. Рядом worker создаёт файл блокировки. |
| `inbox` | Каталог входных JPEG. Его создаёт сервер при старте. |
| `journal` | Путь к журналу. По умолчанию `data/journal.log`. |
| `n` | N из UML, время ожидания при пустой очереди в минутах. |
| `sse_interval` | Интервал проверки статуса для SSE в секундах. |
| `command_timeout` | Лимит времени работы файловой CLI в секундах. |
| `host`, `port` | Адрес и порт HTTP-сервера. |

Относительные пути вычисляются от каталога `config.toml`. Приложение
слушает `127.0.0.1:8000`. Значение `n = 0.02` соответствует 1,2 секунды.

## API и модель данных

1. `POST /api/add-individual` возвращает 201 и `{"key": 1}`. Сервер берёт
   IP и заголовки `Accept-Language`, `X-Platform` и `User-Agent`.
2. Заранее поместите JPEG в `data/inbox`. Отправьте JSON с целым ключом
   `individual` и строкой `payload` в `POST /api/add-assignment`.
   Пример тела: `{"individual":1,"payload":"{\"source\":\"photo.jpg\"}"}`.
   Ответ 202 содержит `key`, `state: waiting` и `enqueued: 1`.
3. `GET /api/assignments/{key}` возвращает состояние, флаг очереди,
   `response` и `error`. Для неизвестного ключа возвращается 404.

ER на рис. 17 реализована таблицами `Individual`, `Assignment` и
`Response`. Связи идут от ответа к заданию и от задания к пользователю.
Временные метки записываются в секундах Unix. `cache_hit` равен 0.

По рис. 18 worker выбирает `waiting` и `executing` по порядку ключей.
Перед запуском CLI фиксируется `executing`. CLI получает входной JPEG
и пишет GIF во временный файл. Успех сохраняет JSON-строку `response`
с полями `gif` (Base64), `width` и `height`. Ошибка сохраняет текст в
`error`. Запись `Response` и перевод задания в `done` либо `exception`
с `enqueued: 0` происходят в одной транзакции. При перезапуске worker
повторно берёт задания в `executing`. Журнал содержит ключ задания,
время, PID и переходы `waiting`, `executing`, `done` или `exception`.

## Три примера

При работающих сервере и worker выполните `python examples/demo.py`.
Скрипт создаёт JPEG в режимах RGB, L (градации серого) и CMYK. Ожидаемые
размеры GIF соответственно 18×12, 13×9 и 10×14 пикселей.


## Асинхронный клиент

`GET /api/assignments/{key}/events` отправляет поток `text/event-stream`.
Первое событие содержит актуальное состояние. При изменении сервер
отправляет событие `status` с JSON в поле `data`. Терминальное событие
`done` или `exception` закрывает поток. Если при подписке задание уже
выполнено, результат приходит первым событием.

```python
import asyncio
from base64 import b64decode
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout
from practice3.client import AsyncClient


async def main():
    async with ClientSession(timeout=ClientTimeout(total=70)) as session:
        api = AsyncClient(session, "http://127.0.0.1:8000")
        individual = await api.register()
        result = await api.convert(individual, "photo.jpg")
        Path("photo.gif").write_bytes(b64decode(result["gif"]))


asyncio.run(main())
```

`register()` создаёт Individual, `submit(individual, source)` возвращает
ключ задания, `wait(key)` читает результат по SSE. Метод
`convert(individual, source)` объединяет постановку и ожидание. Ошибка
конвертации вызывает `AssignmentError`, преждевременное окончание
потока вызывает `ConnectionError`. Тайм-аут задаёт `ClientSession`.


## Тесты и оформление

В активированном окружении выполните:

```text
python -m coverage erase
python -m coverage run -m pytest -q
python -m coverage combine
python -m coverage report -m
python -m pycodestyle --max-line-length=78 src tests examples
python -m radon cc -s -n B src tests examples
```

Тесты поднимают реальный HTTP-сервер на локальном порту, вызывают
`AsyncClient.convert()` и запускают отдельный worker. Проверяются
успех, ошибки, обработка прерванных заданий, пауза N и статусы SSE.
`coverage` объединяет данные API, worker и CLI-конвертера. Отчёт
проверяет все ветви в `src/practice3` с порогом 100%.

Контрольный прогон дал 22 успешных теста. Покрыты все 54 ветви
и 310 операторов, частично покрытых ветвей нет. Три примера дали
GIF 18×12, 13×9 и 10×14.

Исходники находятся в `src/`, тесты в `tests/`. Для запуска есть
`run.bat`. Базы, журнал, результаты примеров, окружение, настройки
редактора и отчёты исключены через `.gitignore`. История содержит
отдельный Conventional Commit для каждого этапа.
