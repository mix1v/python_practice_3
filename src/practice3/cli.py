"""Команды HTTP-сервера, фонового процесса и файлового конвертера."""

import argparse
from pathlib import Path

from aiohttp import web
from PIL import Image

from .api import create_app
from .config import journal_logger, load_config
from .convert import convert
from .store import Store
from .worker import work


def parser():
    """Описать параметры трёх команд."""
    root = argparse.ArgumentParser(prog="practice3")
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("server", "worker"):
        command = commands.add_parser(name)
        command.add_argument(
            "--config", type=Path, default=Path("config.toml"),
        )
    commands.choices["worker"].add_argument("--once", action="store_true")
    command = commands.add_parser("convert")
    command.add_argument("input", type=Path)
    command.add_argument("output", type=Path)
    return root


def convert_files(args, root):
    """Выполнить конвертацию и показать ошибку через stderr."""
    try:
        convert(args.input, args.output)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        root.exit(1, f"Conversion failed: {exc}\n")


def main(argv=None):
    """Запустить выбранную команду."""
    root = parser()
    args = root.parse_args(argv)
    if args.command == "convert":
        convert_files(args, root)
        return
    config, port = load_config(args.config)
    store = Store(config.database)
    config.inbox.mkdir(parents=True, exist_ok=True)
    logger = journal_logger(config.journal)
    try:
        if args.command == "server":
            app = create_app(store, config, logger)
            web.run_app(app, host=config.host, port=port,
                        handler_cancellation=True)
        else:
            work(store, config, logger, once=args.once)
    except KeyboardInterrupt:
        return
    finally:
        for handler in logger.handlers:
            handler.close()
