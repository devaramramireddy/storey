import time
from pathlib import Path

import duckdb
import pytest

from storey_semantic.compiler import QueryError
from storey_semantic.executor import Executor


@pytest.fixture
def executor(tmp_path: Path) -> Executor:
    path = tmp_path / "t.parquet"
    duckdb.sql(f"COPY (SELECT range AS a FROM range(100)) TO '{path}' (FORMAT parquet)")
    return Executor({"ds_t": path})


def test_runs_a_select(executor: Executor) -> None:
    result = executor.run('SELECT SUM("a") AS total FROM "ds_t"')
    assert result.columns == ["total"]
    assert result.rows == [(4950,)]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_parquet('/etc/hosts')",
        "ATTACH '/tmp/evil.db'",
        "INSTALL httpfs",
        "COPY (SELECT 1) TO '/tmp/out.csv'",
        "SET enable_external_access = true",
        "CREATE TABLE x (a INT)",
        "SELECT 1; DROP VIEW ds_t",
    ],
)
def test_sandbox_blocks_escapes(executor: Executor, sql: str) -> None:
    with pytest.raises(QueryError):
        executor.run(sql)


def test_session_level_escapes_are_blocked(executor: Executor) -> None:
    con = executor.connect()
    for sql in [
        "SELECT * FROM read_csv('/etc/passwd')",
        "SET memory_limit='100GB'",
        "SET enable_external_access=true",
        "INSTALL httpfs",
    ]:
        with pytest.raises(duckdb.Error):
            con.execute(sql)


def test_runaway_query_times_out(executor: Executor) -> None:
    started = time.monotonic()
    with pytest.raises(QueryError, match="took too long"):
        executor.run("SELECT COUNT(*) FROM range(100000000000) a", timeout_s=1)
    assert time.monotonic() - started < 10


def test_results_are_capped(executor: Executor) -> None:
    result = executor.run('SELECT "a" FROM "ds_t"', max_rows=10)
    assert len(result.rows) == 10
    assert result.truncated is True


def test_values_are_json_friendly(executor: Executor) -> None:
    result = executor.run(
        "SELECT DATE '2026-01-31' AS d, 1.5::DECIMAL(10,2) AS m FROM \"ds_t\" LIMIT 1"
    )
    assert result.rows == [("2026-01-31", 1.5)]


@pytest.mark.slow
def test_ten_million_rows_grouped_under_a_second(tmp_path: Path) -> None:
    path = tmp_path / "big.parquet"
    duckdb.sql(
        f"""COPY (SELECT (range % 40)::VARCHAR AS community,
                       DATE '2023-01-01' + (range % 1400)::INT AS d,
                       (range % 997) * 1000.0 AS price
                FROM range(10000000)) TO '{path}' (FORMAT parquet)"""
    )
    executor = Executor({"ds_big": path})
    executor.run('SELECT 1 FROM "ds_big" LIMIT 1')  # warm the file cache
    started = time.monotonic()
    result = executor.run(
        'SELECT DATE_TRUNC(\'month\', "d") AS m, "community", SUM("price") '
        'FROM "ds_big" GROUP BY 1, 2'
    )
    elapsed = time.monotonic() - started
    print(f"10M rows grouped in {elapsed:.2f}s")
    [(expected,)] = duckdb.execute(
        f"SELECT COUNT(*) FROM (SELECT DISTINCT DATE_TRUNC('month', d), community "
        f"FROM read_parquet('{path}'))"
    ).fetchall()
    assert len(result.rows) == expected
    assert elapsed < 1.0


def test_non_finite_numbers_become_blank(executor: Executor) -> None:
    """I3: inf/NaN in data would break JSON responses."""
    result = executor.run("SELECT 'inf'::DOUBLE AS a, 'nan'::DOUBLE AS b FROM \"ds_t\" LIMIT 1")
    assert result.rows == [(None, None)]


def test_concurrent_queries_are_limited(tmp_path: Path) -> None:
    """I6: a process-wide gate bounds simultaneous DuckDB sessions."""
    import threading

    from storey_semantic import executor as module

    path = tmp_path / "t.parquet"
    duckdb.execute(f"COPY (SELECT range AS a FROM range(10)) TO '{path}' (FORMAT parquet)")
    ex = Executor({"ds_t": path})
    peak = 0
    active = 0
    lock = threading.Lock()
    original = Executor.connect

    def counting_connect(self: Executor) -> duckdb.DuckDBPyConnection:
        nonlocal peak, active
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return original(self)

    Executor.connect = counting_connect  # type: ignore[method-assign]
    try:
        threads = [
            threading.Thread(target=ex.run, args=('SELECT 1 FROM "ds_t"',)) for _ in range(12)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        Executor.connect = original  # type: ignore[method-assign]
    assert peak <= module.MAX_CONCURRENT


def test_spilling_to_disk_is_disabled(executor: Executor) -> None:
    con = executor.connect()
    [(temp,)] = con.execute("SELECT current_setting('temp_directory')").fetchall()
    assert temp == ""
