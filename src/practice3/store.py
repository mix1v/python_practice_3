"""Очередь и результаты выполнения в SQLite."""

from contextlib import contextmanager
from sqlite3 import Row, connect
from time import time

WAITING = "waiting"
EXECUTING = "executing"
DONE = "done"
EXCEPTION = "exception"
TERMINAL = {DONE, EXCEPTION}

SCHEMA = """
CREATE TABLE IF NOT EXISTS Individual (
    key INTEGER PRIMARY KEY,
    timestamp INTEGER NOT NULL,
    ip TEXT NOT NULL,
    locale TEXT NOT NULL,
    platform TEXT NOT NULL,
    user_agent TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS Assignment (
    key INTEGER PRIMARY KEY,
    timestamp INTEGER NOT NULL,
    payload TEXT NOT NULL,
    individual INTEGER NOT NULL REFERENCES Individual(key),
    state TEXT NOT NULL,
    enqueued INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS Response (
    key INTEGER PRIMARY KEY,
    timestamp INTEGER NOT NULL,
    response TEXT NOT NULL,
    state TEXT NOT NULL,
    error TEXT NOT NULL,
    assignment INTEGER NOT NULL REFERENCES Assignment(key),
    cache_hit INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS assignment_queue ON Assignment(state, key);
CREATE INDEX IF NOT EXISTS response_task ON Response(assignment, key);
"""


class Store:
    """Хранилище с отдельным соединением для каждой операции."""

    def __init__(self, path):
        """Создать директорию и таблицы, если они отсутствуют."""
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.session() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def session(self):
        """Фиксировать транзакцию и закрывать соединение при выходе."""
        db = connect(self.path)
        db.row_factory = Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys = ON")
                yield db
        finally:
            db.close()

    def add_individual(self, metadata):
        """Сохранить клиентские метаданные и вернуть ключ."""
        with self.session() as db:
            return db.execute(
                "INSERT INTO Individual(timestamp, ip, locale, platform,"
                " user_agent) VALUES (?, ?, ?, ?, ?)",
                (int(time()), *metadata),
            ).lastrowid

    def add_assignment(self, individual, payload):
        """Сохранить задачу в состоянии waiting и вернуть ключ."""
        with self.session() as db:
            return db.execute(
                "INSERT INTO Assignment(timestamp, payload, individual,"
                " state, enqueued) VALUES (?, ?, ?, ?, 1)",
                (int(time()), payload, individual, WAITING),
            ).lastrowid

    def pending(self):
        """Выбрать новые и прерванные задания в порядке ключей."""
        with self.session() as db:
            return db.execute(
                "SELECT key, payload FROM Assignment"
                " WHERE state IN (?, ?) ORDER BY key",
                (WAITING, EXECUTING),
            ).fetchall()

    def mark_executing(self, key):
        """Зафиксировать начало обработки до запуска CLI."""
        with self.session() as db:
            db.execute(
                "UPDATE Assignment SET state = ? WHERE key = ?",
                (EXECUTING, key),
            )

    def finish(self, key, state, response, error):
        """Атомарно сохранить Response и обновить Assignment."""
        with self.session() as db:
            db.execute(
                "INSERT INTO Response(timestamp, response, state, error,"
                " assignment, cache_hit) VALUES (?, ?, ?, ?, ?, 0)",
                (int(time()), response, state, error, key),
            )
            db.execute(
                "UPDATE Assignment SET state = ?, enqueued = 0"
                " WHERE key = ?",
                (state, key),
            )

    def status(self, key):
        """Вернуть текущее состояние и последний Response, если он есть."""
        with self.session() as db:
            row = db.execute(
                "SELECT a.key, a.state, a.enqueued, r.response, r.error"
                " FROM Assignment a LEFT JOIN Response r ON r.key ="
                " (SELECT MAX(key) FROM Response WHERE assignment = a.key)"
                " WHERE a.key = ?",
                (key,),
            ).fetchone()
        return dict(row) if row is not None else None
