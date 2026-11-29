"""Functions for test_isolate; importable by spawned children."""

import time

from storey_ingest.schema import IngestError


def add(a: int, b: int) -> int:
    return a + b


def sleep(seconds: float) -> None:
    time.sleep(seconds)


def ingest_error() -> None:
    raise IngestError("The file is empty")


def crash() -> None:
    raise RuntimeError("internal detail")


def hog() -> None:
    blocks = []
    while True:
        blocks.append(bytearray(50 * 1024 * 1024))
