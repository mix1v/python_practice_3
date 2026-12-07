"""Фоновый процесс, запускающий файловый конвертер для каждой задачи."""

import base64
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from PIL import Image

from .store import DONE, EXCEPTION


def source_file(payload, inbox):
    """Разрешить безопасное имя JPEG внутри входного каталога."""
    params = json.loads(payload)
    if not isinstance(params, dict):
        raise ValueError("payload must contain a source object")
    name = params.get("source")
    if not isinstance(name, str) or not name:
        raise ValueError("source must be a non-empty filename")
    source = (inbox / name).resolve()
    root = inbox.resolve()
    if source == root or not source.is_relative_to(root):
        raise ValueError("source must be inside inbox")
    return source


def calculate(payload, config):
    """Передать CLI исходный файл и прочитать готовый GIF из файла."""
    source = source_file(payload, config.inbox)
    with TemporaryDirectory() as directory:
        output = Path(directory) / "result.gif"
        command = [
            sys.executable, "-X", "utf8", "-m", "practice3", "convert",
            str(source), str(output),
        ]
        run = subprocess.run(
            command, capture_output=True, encoding="utf-8",
            errors="replace", timeout=config.command_timeout,
        )
        if run.returncode:
            raise ValueError(run.stderr.strip())
        with Image.open(output) as image:
            width, height = image.size
        gif = base64.b64encode(output.read_bytes()).decode("ascii")
    return json.dumps({"gif": gif, "width": width, "height": height})


def execute(record, store, config, logger):
    """Провести задание из executing в done либо exception."""
    key = record["key"]
    store.mark_executing(key)
    logger.info("assignment=%d state=executing", key)
    try:
        response = calculate(record["payload"], config)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        error = str(exc)
        store.finish(key, EXCEPTION, "", error)
        logger.info("assignment=%d state=exception error=%r", key, error)
    else:
        store.finish(key, DONE, response, "")
        logger.info("assignment=%d state=done", key)


def process_batch(store, config, logger):
    """Последовательно обработать текущий снимок очереди."""
    records = store.pending()
    for record in records:
        execute(record, store, config, logger)
    return len(records)


def work(store, config, logger, once=False):
    """Опрашивать очередь, удерживая блокировку отдельной базы SQLite."""
    lock = config.database.with_suffix(".worker.sqlite3")
    with closing(sqlite3.connect(lock, timeout=0)) as guard:
        guard.execute("BEGIN EXCLUSIVE")
        while True:
            count = process_batch(store, config, logger)
            if once:
                return
            if not count:
                logger.debug("queue=empty wait_minutes=%g", config.n)
                sleep(config.idle_seconds)
