"""Run compiled SQL in a sandboxed, read-only DuckDB session (§8.1, ADR 0003).

- in-memory database, views over allow-listed Parquet files only
- external access disabled, extensions never installed or loaded
- configuration locked, memory and thread limits, a statement timeout
- only a single SELECT statement is accepted
"""

import math
import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from storey_semantic.compiler import QueryError
from storey_semantic.model import SemanticModel

MAX_ROWS = 10_000
MAX_CONCURRENT = 4  # DuckDB sessions per process (review I6)
QUEUE_TIMEOUT_S = 20
_gate = threading.BoundedSemaphore(MAX_CONCURRENT)


@dataclass
class Result:
    columns: list[str]
    rows: list[tuple[Any, ...]]
    truncated: bool = False
    sql: str = field(default="", repr=False)


def _plain(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None  # inf/NaN can't be sent as JSON
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else None
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return value


def _require_select(sql: str) -> None:
    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except ParseError:
        raise QueryError("Only SELECT queries can run") from None
    if len(statements) != 1 or not isinstance(statements[0], exp.Select | exp.Union):
        raise QueryError("Only SELECT queries can run")


class Executor:
    def __init__(self, views: dict[str, Path], memory_limit: str = "1GB", threads: int = 2) -> None:
        self.views = {name: Path(path).resolve() for name, path in views.items()}
        self.memory_limit = memory_limit
        self.threads = threads

    def connect(self) -> duckdb.DuckDBPyConnection:
        con = duckdb.connect(
            ":memory:",
            config={
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
                "memory_limit": self.memory_limit,
                "threads": self.threads,
                "temp_directory": "",  # never spill to disk
            },
        )
        con.execute("SET allowed_paths = ?", [[str(p) for p in self.views.values()]])
        con.execute("SET enable_external_access = false")
        for name, path in self.views.items():
            view = exp.to_identifier(name, quoted=True).sql("duckdb")
            source = exp.Literal.string(str(path)).sql("duckdb")
            # Identifier and path are escaped by SQLGlot; this runs before the lock.
            con.execute(f"CREATE VIEW {view} AS SELECT * FROM read_parquet({source})")  # noqa: S608
        con.execute("SET lock_configuration = true")
        return con

    def run(self, sql: str, timeout_s: float = 10, max_rows: int = MAX_ROWS) -> Result:
        _require_select(sql)
        if not _gate.acquire(timeout=QUEUE_TIMEOUT_S):
            raise QueryError("The data engine is busy. Please try again in a moment.")
        try:
            return self._run(sql, timeout_s, max_rows)
        finally:
            _gate.release()

    def _run(self, sql: str, timeout_s: float, max_rows: int) -> Result:
        con = self.connect()
        timer = threading.Timer(timeout_s, con.interrupt)
        timer.start()
        try:
            cursor = con.execute(sql)
            columns = [d[0] for d in cursor.description or []]
            rows = cursor.fetchmany(max_rows + 1)
        except duckdb.InterruptException:
            raise QueryError("This query took too long. Try fewer groups or a filter.") from None
        except duckdb.OutOfMemoryException:
            raise QueryError(
                "This query needed too much memory. Try fewer groups or a filter."
            ) from None
        except duckdb.Error as err:
            raise QueryError(f"This query could not run: {str(err).splitlines()[0]}") from None
        finally:
            timer.cancel()
            con.close()
        truncated = len(rows) > max_rows
        return Result(
            columns, [tuple(_plain(v) for v in r) for r in rows[:max_rows]], truncated, sql
        )


def executor_for(model: SemanticModel) -> Executor:
    return Executor({d.view: Path(d.parquet_path) for d in model.datasets})
