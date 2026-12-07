"""Проверки HTTP API, SSE и отдельного процесса worker."""

import asyncio
import base64
import io
import sys
from contextlib import asynccontextmanager

import pytest
from aiohttp import ClientResponseError, ClientSession, ClientTimeout, web
from aiohttp.test_utils import TestServer
from PIL import Image

from practice3.api import MAX_KEY, create_app
from practice3.client import AssignmentError, AsyncClient
from practice3.store import DONE, EXCEPTION, EXECUTING, WAITING

MISSING_KEY = 42
GIF_SIZE = (14, 8)
HTTP_ACCEPTED = 202
HTTP_BAD_REQUEST = 400
HTTP_NOT_FOUND = 404
ENQUEUED = 1
DEQUEUED = 0
WORKER_OK = 0


@asynccontextmanager
async def running_api(env):
    """Поднять HTTP-сервер на свободном loopback-порту."""
    app = create_app(env.store, env.config, env.logger)
    async with TestServer(app, handler_cancellation=True) as server:
        timeout = ClientTimeout(total=15)
        async with ClientSession(timeout=timeout) as session:
            base = str(server.make_url("/")).rstrip("/")
            yield session, base, AsyncClient(session, base)


async def run_worker(env):
    """Запустить отдельный worker и дождаться его штатного выхода."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "practice3", "worker",
        "--config", str(env.path), "--once",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, errors = await asyncio.wait_for(process.communicate(), 15)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise
    assert process.returncode == WORKER_OK, errors.decode()


async def wait_queued(store):
    """Дождаться постановки задачи клиентом до запуска worker."""
    for _ in range(100):
        records = store.pending()
        if records:
            return records[0]["key"]
        await asyncio.sleep(0.01)
    raise AssertionError("assignment was not enqueued")


def assert_response(raw):
    """Проверить формат, содержимое и размеры реальных байтов GIF."""
    assert (raw["width"], raw["height"]) == GIF_SIZE
    with Image.open(io.BytesIO(base64.b64decode(raw["gif"]))) as output:
        assert output.format == "GIF"
        assert output.size == GIF_SIZE


def test_client_converts_via_sse(env):
    """Асинхронный клиент ждёт, пока worker конвертирует JPEG."""
    source = env.config.inbox / "Фото.jpg"
    Image.new("RGB", GIF_SIZE, "red").save(source)

    async def scenario():
        async with running_api(env) as (session, base, client):
            individual = await client.register()
            conversion = client.convert(individual, source.name)
            task = asyncio.create_task(conversion)
            key = await wait_queued(env.store)
            assert env.store.status(key)["state"] == WAITING
            status_url = f"{base}/api/assignments/{key}"
            async with session.get(status_url) as reply:
                status = await reply.json()
            assert status["response"] is None
            assert status["enqueued"] == ENQUEUED
            await asyncio.sleep(env.config.sse_interval * 3)
            assert not task.done()
            await run_worker(env)
            assert_response(await task)
            finished = env.store.status(key)
            assert finished["state"] == DONE
            assert finished["enqueued"] == DEQUEUED
            assert_response(await client.wait(key))
            return key

    key = asyncio.run(scenario())
    journal = env.config.journal.read_text(encoding="utf-8")
    entries = [f"assignment={key} state={state}" for state in
               (WAITING, EXECUTING, DONE)]
    assert all(entry in journal for entry in entries)
    assert sorted(journal.index(entry) for entry in entries) == [
        journal.index(entry) for entry in entries
    ]


def test_worker_recovers_executing_and_records_failure(env):
    """Прерванное задание повторяется, ошибка доходит до SSE-клиента."""
    async def scenario():
        async with running_api(env) as (_, _, client):
            individual = await client.register()
            first = await client.submit(individual, "missing.jpg")
            env.store.mark_executing(first)
            second = await client.submit(individual, "other-missing.jpg")
            await run_worker(env)
            with pytest.raises(AssignmentError, match="missing.jpg"):
                await client.wait(first)
            assert env.store.status(first)["state"] == EXCEPTION
            assert env.store.status(second)["state"] == EXCEPTION
            assert not env.store.pending()
            return first, second

    first, second = asyncio.run(scenario())
    text = env.config.journal.read_text(encoding="utf-8")
    assert f"assignment={first} state=exception" in text
    assert text.index(f"assignment={first} state=exception") < text.index(
        f"assignment={second} state=executing",
    )
    with env.store.session() as db:
        rows = db.execute(
            "SELECT assignment, state, response, cache_hit FROM Response"
            " ORDER BY key",
        ).fetchall()
    assert [tuple(row) for row in rows] == [
        (first, EXCEPTION, "", 0), (second, EXCEPTION, "", 0),
    ]


def test_http_rejects_bad_requests(env):
    """Проверить ошибки JSON, ключей, внешних связей и SSE."""
    async def scenario():
        async with running_api(env) as (session, base, client):
            url = f"{base}/api/add-assignment"
            async with session.post(url, data="{") as reply:
                assert reply.status == HTTP_BAD_REQUEST
            for body in ([], {}, {"individual": True}, {"individual": 1}):
                async with session.post(url, json=body) as reply:
                    assert reply.status == HTTP_BAD_REQUEST
            unknown = {"individual": MISSING_KEY, "payload": "{}"}
            async with session.post(url, json=unknown) as reply:
                assert reply.status == HTTP_NOT_FOUND
            for key in (MISSING_KEY, 0, MAX_KEY + 1):
                async with session.get(
                    f"{base}/api/assignments/{key}",
                ) as reply:
                    assert reply.status == HTTP_NOT_FOUND
            individual = await client.register()
            body = {"individual": individual, "payload": "{}"}
            async with session.post(url, json=body) as reply:
                assert reply.status == HTTP_ACCEPTED
                queued = await reply.json()
            assert queued["state"] == WAITING
            assert queued["enqueued"] == ENQUEUED
            with pytest.raises(ClientResponseError) as raised:
                await client.wait(MISSING_KEY)
            assert raised.value.status == HTTP_NOT_FOUND

    asyncio.run(scenario())


def test_client_reports_early_stream_end():
    """Поток, закрытый до терминального события, даёт ошибку связи."""
    async def ended(_):
        """Сымитировать завершение потока после первого статуса."""
        data = 'event: status\ndata: {"state": "waiting"}\n\n'
        return web.Response(text=data, content_type="text/event-stream")

    async def scenario():
        app = web.Application()
        app.router.add_get("/api/assignments/1/events", ended)
        async with TestServer(app, handler_cancellation=True) as server:
            async with ClientSession() as session:
                client = AsyncClient(session, str(server.make_url("/")))
                with pytest.raises(ConnectionError, match="before"):
                    await client.wait(1)

    asyncio.run(scenario())
