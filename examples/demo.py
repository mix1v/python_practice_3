"""Три примера постановки заданий через HTTP API."""

import base64
import io
import json
from pathlib import Path
from time import monotonic, sleep
from urllib.request import Request, urlopen

from PIL import Image

from practice3.config import load_config

DEMO_TIMEOUT = 30
POLL_INTERVAL = 0.1
SAMPLES = (
    ("demo-rgb.jpg", "RGB", (18, 12), "red"),
    ("demo-gray.jpg", "L", (13, 9), 128),
    ("demo-cmyk.jpg", "CMYK", (10, 14), (255, 0, 0, 0)),
)


def request(url, body=None):
    """Выполнить GET или POST и разобрать JSON."""
    if body is None:
        query = Request(url)
    else:
        body = json.dumps(body).encode()
        query = Request(url, body, {"Content-Type": "application/json"})
    with urlopen(query, timeout=DEMO_TIMEOUT) as result:
        return json.load(result)


def await_result(url):
    """Дождаться результата примера с ограничением по времени."""
    deadline = monotonic() + DEMO_TIMEOUT
    while monotonic() < deadline:
        status = request(url)
        if status["state"] == "done":
            return json.loads(status["response"])
        if status["state"] == "exception":
            raise RuntimeError(status["error"])
        sleep(POLL_INTERVAL)
    raise TimeoutError(url)


def main():
    """Создать JPEG трёх типов и проверить размеры полученных GIF."""
    config, port = load_config(Path("config.toml"))
    base = f"http://{config.host}:{port}/api"
    individual = request(f"{base}/add-individual", {})["key"]
    jobs = []
    for name, mode, size, color in SAMPLES:
        Image.new(mode, size, color).save(config.inbox / name, "JPEG")
        body = {"individual": individual,
                "payload": json.dumps({"source": name})}
        key = request(f"{base}/add-assignment", body)["key"]
        jobs.append((key, mode, size))
    for key, mode, size in jobs:
        response = await_result(f"{base}/assignments/{key}")
        raw = base64.b64decode(response["gif"])
        with Image.open(io.BytesIO(raw)) as gif:
            actual = gif.size
            assert gif.format == "GIF" and actual == size, actual
        print(f"{mode}: assignment={key}, GIF {actual[0]}x{actual[1]}")


if __name__ == "__main__":
    main()
