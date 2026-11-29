"""Entry points run in an isolated child process (see isolate.py)."""

from pathlib import Path

from storey_ingest.detect import detect_format
from storey_ingest.propose import propose
from storey_ingest.scan import Scanner, blocked
from storey_ingest.schema import FileFormat, TableProposal


def propose_file(
    scanner: Scanner, path: Path, filename: str
) -> tuple[FileFormat, list[TableProposal]]:
    try:
        fmt = detect_format(path, filename)
        scanner.scan(path, fmt)
        return fmt, propose(path, fmt)
    except PermissionError as exc:  # host antivirus quarantined the file
        raise blocked("the server's security software prevented reading it") from exc
