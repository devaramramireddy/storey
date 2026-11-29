import sys
import time

import pytest
from isolate_helpers import add, crash, hog, ingest_error, sleep

from storey_ingest.isolate import run_isolated
from storey_ingest.schema import IngestError


def test_returns_the_result() -> None:
    assert run_isolated(add, 2, 3, timeout=30) == 5


def test_timeout_kills_the_child() -> None:
    started = time.monotonic()
    with pytest.raises(IngestError, match="took too long"):
        run_isolated(sleep, 30, timeout=1)
    assert time.monotonic() - started < 10


def test_ingest_errors_pass_through() -> None:
    with pytest.raises(IngestError, match="The file is empty"):
        run_isolated(ingest_error, timeout=30)


def test_other_errors_become_runtime_errors_without_details_lost() -> None:
    with pytest.raises(RuntimeError, match="internal detail"):
        run_isolated(crash, timeout=30)


@pytest.mark.slow
@pytest.mark.skipif(sys.platform == "darwin", reason="macOS ignores RLIMIT_AS")
def test_memory_limit_stops_a_runaway_parse() -> None:
    with pytest.raises(IngestError, match=r"memory|too long"):
        run_isolated(hog, timeout=20, memory_mb=300)
