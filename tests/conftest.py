"""Реальная база, конфигурация и журнал для тестового окружения."""

from types import SimpleNamespace

import pytest

from practice3.config import journal_logger, load_config
from practice3.store import Store

TEST_CONFIG = """
database = "data/assignments.sqlite3"
inbox = "data/inbox"
journal = "data/journal.log"
n = 0.001
sse_interval = 0.01
command_timeout = 15.0
host = "127.0.0.1"
port = 0
"""


@pytest.fixture
def env(tmp_path):
    """Создать изолированный каталог и закрыть журнал после теста."""
    path = tmp_path / "config.toml"
    path.write_text(TEST_CONFIG, encoding="utf-8")
    config, _ = load_config(path)
    config.inbox.mkdir(parents=True)
    store = Store(config.database)
    logger = journal_logger(config.journal)
    try:
        yield SimpleNamespace(
            path=path, config=config, store=store, logger=logger,
        )
    finally:
        for handler in logger.handlers:
            handler.close()
