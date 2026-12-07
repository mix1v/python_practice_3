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
