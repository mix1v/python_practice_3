"""HTTP API для постановки задач и чтения их состояний."""

from json import JSONDecodeError
from sqlite3 import IntegrityError

from aiohttp import web

from .store import WAITING

MAX_KEY = 2**63 - 1
MIN_KEY = 1
STORE = web.AppKey("store")
LOGGER = web.AppKey("journal")
CONFIG = web.AppKey("config")


def valid_key(key):
    """Проверить ключ в диапазоне положительных SQLite INTEGER."""
    return type(key) is int and MIN_KEY <= key <= MAX_KEY


def unknown_assignment():
    """Вернуть HTTP-ошибку для отсутствующего задания."""
    return web.HTTPNotFound(
        text='{"error":"assignment not found"}',
        content_type="application/json",
    )


def current_assignment(request):
    """Найти запись по ключу из маршрута."""
    key = int(request.match_info["key"])
    if not valid_key(key):
        raise unknown_assignment()
    data = request.app[STORE].status(key)
    if data is None:
        raise unknown_assignment()
    return data


async def add_individual(request):
    """Создать Individual из IP и клиентских заголовков."""
    fields = request.headers
    metadata = (
        request.remote or "",
        fields.get("Accept-Language", ""),
        fields.get("X-Platform", ""),
        fields.get("User-Agent", ""),
    )
    key = request.app[STORE].add_individual(metadata)
    return web.json_response({"key": key}, status=201)


async def add_assignment(request):
    """Поставить задание в очередь без запуска конвертации."""
    try:
        body = await request.json()
    except (JSONDecodeError, UnicodeError):
        return web.json_response({"error": "invalid JSON"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"error": "expected an object"}, status=400)
    individual = body.get("individual")
    payload = body.get("payload")
    if not valid_key(individual) or not isinstance(payload, str):
        error = {"error": "invalid individual or payload"}
        return web.json_response(error, status=400)
    try:
        key = request.app[STORE].add_assignment(individual, payload)
    except IntegrityError:
        return web.json_response({"error": "unknown individual"}, status=404)
    request.app[LOGGER].info("assignment=%d state=waiting", key)
    data = {"key": key, "state": WAITING, "enqueued": 1}
    return web.json_response(data, status=202)


async def assignment_status(request):
    """Вернуть состояние задачи и сохранённый результат."""
    return web.json_response(current_assignment(request))


def create_app(store, config, logger):
    """Собрать HTTP-приложение."""
    app = web.Application()
    app[STORE] = store
    app[CONFIG] = config
    app[LOGGER] = logger
    app.router.add_post("/api/add-individual", add_individual)
    app.router.add_post("/api/add-assignment", add_assignment)
    app.router.add_get(r"/api/assignments/{key:[0-9]{1,19}}",
                       assignment_status)
    return app
