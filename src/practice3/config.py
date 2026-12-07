"""Настройки API и фонового процесса."""

import logging
import tomllib
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

SECONDS_PER_MINUTE = 60
MIN_DURATION = 0
MIN_PORT = 0
MAX_PORT = 65535


@dataclass(frozen=True)
class Config:
    """Общая конфигурация API и worker."""

    database: Path
    inbox: Path
    journal: Path
    n: float
    sse_interval: float
    command_timeout: float
    host: str

    @property
    def idle_seconds(self):
        """Перевести N минут в секунды."""
        return self.n * SECONDS_PER_MINUTE


def load_config(path):
    """Прочитать TOML и разрешить пути относительно его каталога."""
    path = Path(path).resolve()
    with path.open("rb") as stream:
        values = tomllib.load(stream)
    port = values.pop("port")
    if type(port) is not int or not MIN_PORT <= port <= MAX_PORT:
        raise ValueError("port must be an integer from 0 to 65535")
    for field in ("database", "inbox", "journal"):
        values[field] = path.parent / values[field]
    for field in ("n", "sse_interval", "command_timeout"):
        value = values[field]
        if not isfinite(value) or value <= MIN_DURATION:
            raise ValueError(f"{field} must be finite and positive")
    return Config(**values), port


def journal_logger(path):
    """Открыть журнал процесса в режиме добавления."""
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.Logger("practice3")
    handler = logging.FileHandler(path, encoding="utf-8")
    pattern = "%(asctime)s pid=%(process)d %(message)s"
    handler.setFormatter(logging.Formatter(pattern))
    logger.addHandler(handler)
    return logger
