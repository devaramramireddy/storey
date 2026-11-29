"""Upload safety scanning (ADR 0013). Runs in the worker before any parsing."""

import socket
import struct
import zipfile
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

from storey_ingest.schema import FileFormat, IngestError

EICAR_MARKER = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
MAX_EXPANSION = 20
MAX_UNCOMPRESSED = 2 * 1024**3
MAX_ENTRIES = 10_000


def blocked(reason: str) -> IngestError:
    return IngestError(f"This file was blocked by the virus and safety scan: {reason}.")


class Scanner(Protocol):
    def scan(self, path: Path, fmt: FileFormat) -> None: ...


class BuiltinScanner:
    """Blocks known-dangerous file shapes. Not a signature scanner (see ADR 0013)."""

    @staticmethod
    def check_bytes(head: bytes) -> None:
        if EICAR_MARKER in head:
            raise blocked("it matches the EICAR test signature")

    def scan(self, path: Path, fmt: FileFormat) -> None:
        try:
            with path.open("rb") as f:
                head = f.read(64 * 1024)
        except PermissionError as exc:  # host antivirus quarantined it
            raise blocked("the server's security software prevented reading it") from exc
        self.check_bytes(head)
        if fmt == "xlsx":
            self._scan_zip(path)

    @staticmethod
    def _scan_zip(path: Path) -> None:
        try:
            with zipfile.ZipFile(path) as z:
                infos = z.infolist()
        except zipfile.BadZipFile as exc:
            raise IngestError("This Excel file could not be read. It may be damaged.") from exc
        if len(infos) > MAX_ENTRIES:
            raise blocked("it contains too many parts")
        total = 0
        for info in infos:
            if info.flag_bits & 0x1:
                raise blocked("it contains encrypted parts")
            if info.filename.lower().endswith("vbaproject.bin"):
                raise blocked("it contains macros")
            total += info.file_size
        if total > MAX_UNCOMPRESSED or total > MAX_EXPANSION * max(1, path.stat().st_size):
            raise blocked("it expands to a suspiciously large size (possible zip bomb)")


class ClamdScanner:
    """Streams the file to an operator-provided clamd (INSTREAM). Not shipped by us."""

    def __init__(self, url: str, timeout: float = 30.0) -> None:
        parsed = urlparse(url)
        self.host, self.port = parsed.hostname or "localhost", parsed.port or 3310
        self.timeout = timeout

    def scan(self, path: Path, fmt: FileFormat) -> None:
        BuiltinScanner().scan(path, fmt)
        try:
            with socket.create_connection((self.host, self.port), self.timeout) as sock:
                sock.sendall(b"zINSTREAM\0")
                with path.open("rb") as f:
                    while chunk := f.read(64 * 1024):
                        sock.sendall(struct.pack("!L", len(chunk)) + chunk)
                sock.sendall(struct.pack("!L", 0))
                reply = sock.recv(4096).decode(errors="replace").strip("\0\n ")
        except OSError as exc:
            raise IngestError("The virus scanner is unavailable. Please try again later.") from exc
        if reply.endswith("FOUND"):
            raise blocked(reply.removeprefix("stream: ").removesuffix(" FOUND"))
        if not reply.endswith("OK"):
            raise IngestError("The virus scanner could not check this file. Please try again.")
