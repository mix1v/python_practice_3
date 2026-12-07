"""Проверки конфигурации, CLI и отказов фонового процесса."""

import json
import sqlite3
import subprocess
from contextlib import closing

import pytest
from PIL import Image

from practice3 import cli, worker
from practice3.config import load_config
from practice3.convert import convert
from practice3.store import EXCEPTION

PORT = 0
EXIT_ERROR = 1
EXPECTED_SECONDS = 0.06


@pytest.mark.parametrize("value", ['"8000"', "-1", "65536"])
def test_invalid_port(env, value):
    """Отклонить неверный тип или диапазон номера порта."""
    text = env.path.read_text().replace("port = 0", f"port = {value}")
    env.path.write_text(text)
    with pytest.raises(ValueError, match="port"):
        load_config(env.path)


@pytest.mark.parametrize("value", ["nan", "0", "-1"])
def test_invalid_interval(env, value):
    """Отклонить нефинитное или неположительное N."""
    text = env.path.read_text().replace("n = 0.001", f"n = {value}")
    env.path.write_text(text)
    with pytest.raises(ValueError, match="finite and positive"):
        load_config(env.path)


@pytest.mark.parametrize("data", [
    "[]", "{", "{}", '{"source":123}', '{"source":""}',
    '{"source":"."}', '{"source":"../escape.jpg"}',
])
def test_bad_file_payload(env, data):
    """Неверный payload фиксируется как ошибка выполнения."""
    individual = env.store.add_individual(("", "", "", ""))
    key = env.store.add_assignment(individual, data)
    worker.work(env.store, env.config, env.logger, once=True)
    result = env.store.status(key)
    assert result["state"] == EXCEPTION
    assert result["error"]


def test_idle_interval_after_nonempty_batch(env, monkeypatch):
    """Worker ждёт N минут только после опустошения очереди."""
    individual = env.store.add_individual(("", "", "", ""))
    key = env.store.add_assignment(individual, "{}")

    def verify_sleep(duration):
        """Проверить момент и длительность паузы."""
        assert duration == pytest.approx(EXPECTED_SECONDS)
        assert env.store.status(key)["state"] == EXCEPTION
        assert not env.store.pending()
        raise KeyboardInterrupt

    monkeypatch.setattr(worker, "sleep", verify_sleep)
    cli.main(["worker", "--config", str(env.path)])


def test_second_worker_cannot_claim_same_database(env):
    """Не допустить двух одновременно работающих worker для одной БД."""
    lock = env.config.database.with_suffix(".worker.sqlite3")
    with closing(sqlite3.connect(lock)) as active:
        active.execute("BEGIN EXCLUSIVE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            worker.work(env.store, env.config, env.logger, once=True)


def test_worker_records_timeout(env, monkeypatch):
    """Сохранить тайм-аут запуска CLI в Response."""
    def too_slow(command, **options):
        """Сымитировать зависание дочернего процесса."""
        raise subprocess.TimeoutExpired(command, options["timeout"])

    monkeypatch.setattr(worker.subprocess, "run", too_slow)
    individual = env.store.add_individual(("", "", "", ""))
    payload = json.dumps({"source": "input.jpg"})
    key = env.store.add_assignment(individual, payload)
    worker.work(env.store, env.config, env.logger, once=True)
    result = env.store.status(key)
    assert result["state"] == EXCEPTION
    assert "timed out" in result["error"]


def test_server_command_uses_config(env, monkeypatch):
    """Передать параметры HTTP-запуска из TOML в aiohttp."""
    calls = []

    def launch(app, **options):
        """Запомнить маршруты и настройки порта."""
        calls.append((app, options))

    monkeypatch.setattr(cli.web, "run_app", launch)
    cli.main(["server", "--config", str(env.path)])
    (app, options), = calls
    assert options == {
        "host": env.config.host, "port": PORT, "handler_cancellation": True,
    }
    assert "/api/add-assignment" in {
        route.resource.canonical for route in app.router.routes()
    }


def test_converter_preserves_source_and_checks_format(tmp_path):
    """Не перезаписывать входной файл и отклонять формат, отличный от JPEG."""
    png = tmp_path / "input.png"
    output = tmp_path / "output.gif"
    Image.new("RGB", (4, 6), "red").save(png)
    with pytest.raises(ValueError, match="different files"):
        convert(png, png)
    with pytest.raises(SystemExit) as exc:
        cli.main(["convert", str(png), str(output)])
    assert exc.value.code == EXIT_ERROR
    assert png.is_file()
    assert not output.exists()
