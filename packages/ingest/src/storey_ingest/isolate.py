"""Run parsing in a child process with time and memory limits (ING-8 isolation).

A runaway parse (huge workbook, decompression trick) is killed without taking
the worker down, and timeouts really stop the work, unlike threads.
"""

import contextlib
import multiprocessing
import resource
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

from storey_ingest.schema import IngestError

TOO_SLOW = "Reading this file took too long. Try a smaller file, or save it as CSV."
TOO_BIG = "This file needs more memory than we allow. Try a smaller file, or save it as CSV."


def _child(
    conn: Connection, func: Callable[..., Any], args: tuple[Any, ...], memory_mb: int | None
) -> None:
    if memory_mb:
        limit = memory_mb * 1024 * 1024
        # Not supported on every platform (macOS ignores it).
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    try:
        conn.send(("ok", func(*args)))
    except IngestError as exc:
        conn.send(("ingest", str(exc)))
    except MemoryError:
        conn.send(("memory", ""))
    except BaseException as exc:  # report, never hang the parent
        conn.send(("error", f"{type(exc).__name__}: {exc}"))
    finally:
        conn.close()


def run_isolated[T](
    func: Callable[..., T], *args: Any, timeout: float, memory_mb: int | None = None
) -> T:
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_child, args=(child, func, args, memory_mb), daemon=True)
    process.start()
    child.close()
    try:
        if not parent.poll(timeout):
            raise IngestError(TOO_SLOW)
        try:
            kind, payload = parent.recv()
        except EOFError:  # child died without answering (killed for memory, crashed)
            raise IngestError(TOO_BIG) from None
    finally:
        if process.is_alive():
            process.kill()
        process.join(5)
        parent.close()
    if kind == "ok":
        return payload  # type: ignore[no-any-return]
    if kind == "ingest":
        raise IngestError(payload)
    if kind == "memory":
        raise IngestError(TOO_BIG)
    raise RuntimeError(payload)
