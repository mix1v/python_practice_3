"""Асинхронный клиент HTTP API с ожиданием результата по SSE."""

import json

from .store import DONE, EXCEPTION


class AssignmentError(RuntimeError):
    """Фоновый процесс сохранил ошибку выполнения задания."""


class AsyncClient:
    """Использовать переданный aiohttp.ClientSession для HTTP и SSE."""

    def __init__(self, session, base_url):
        """Сохранить сессию и адрес сервера без завершающего слеша."""
        self.session = session
        self.base = base_url.rstrip("/") + "/api"

    async def register(self):
        """Создать Individual и вернуть ключ."""
        async with self.session.post(f"{self.base}/add-individual") as reply:
            reply.raise_for_status()
            return (await reply.json())["key"]

    async def submit(self, individual, source):
        """Поставить JPEG из входного каталога в очередь."""
        body = {
            "individual": individual,
            "payload": json.dumps({"source": source}),
        }
        async with self.session.post(
            f"{self.base}/add-assignment", json=body,
        ) as reply:
            reply.raise_for_status()
            return (await reply.json())["key"]

    async def wait(self, key):
        """Получить результат из SSE или передать ошибку вызывающему коду."""
        url = f"{self.base}/assignments/{key}/events"
        headers = {"Accept": "text/event-stream"}
        async with self.session.get(url, headers=headers) as reply:
            reply.raise_for_status()
            async for line in reply.content:
                if not line.startswith(b"data: "):
                    continue
                status = json.loads(line[len(b"data: "):])
                state = status["state"]
                if state == DONE:
                    return json.loads(status["response"])
                if state == EXCEPTION:
                    raise AssignmentError(status["error"])
        raise ConnectionError("SSE ended before the assignment finished")

    async def convert(self, individual, source):
        """Создать задачу, дождаться данных по SSE и вернуть результат."""
        return await self.wait(await self.submit(individual, source))
