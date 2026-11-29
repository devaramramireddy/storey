import io
import zipfile
from pathlib import Path

import pytest

from storey_ingest.scan import BuiltinScanner
from storey_ingest.schema import IngestError

# Assembled at runtime so this source file itself never contains the signature.
EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode()
SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_clean_files_pass() -> None:
    BuiltinScanner().scan(SAMPLES / "transactions.csv", "csv")
    BuiltinScanner().scan(SAMPLES / "storey-sample.xlsx", "xlsx")


def test_eicar_signature_detected_in_bytes() -> None:
    with pytest.raises(IngestError, match="EICAR"):
        BuiltinScanner.check_bytes(b"header\n" + EICAR)
    BuiltinScanner.check_bytes(b"city,units\nDubai,5\n")


def test_eicar_file_blocked_by_us_or_by_host_antivirus(tmp_path: Path) -> None:
    # On machines with antivirus (macOS XProtect included) the OS may quarantine
    # the file before we read it; either way the upload must be blocked, not crash.
    path = tmp_path / "a.csv"
    path.write_bytes(EICAR)
    with pytest.raises(IngestError, match="blocked by the virus and safety scan"):
        BuiltinScanner().scan(path, "csv")


def test_macro_workbook_blocked(tmp_path: Path) -> None:
    path = tmp_path / "a.xlsx"
    path.write_bytes(zip_bytes({"[Content_Types].xml": b"<x/>", "xl/vbaProject.bin": b"\x00"}))
    with pytest.raises(IngestError, match="macros"):
        BuiltinScanner().scan(path, "xlsx")


def test_zip_bomb_blocked(tmp_path: Path) -> None:
    path = tmp_path / "a.xlsx"
    path.write_bytes(zip_bytes({"xl/worksheets/sheet1.xml": b"0" * 5_000_000}))
    with pytest.raises(IngestError, match="expands"):
        BuiltinScanner().scan(path, "xlsx")


def test_encrypted_zip_entry_blocked(tmp_path: Path) -> None:
    data = bytearray(zip_bytes({"xl/workbook.xml": b"<x/>"}))
    # Set the "encrypted" flag bit in both the local header and the central directory.
    data[6] |= 0x01
    central = data.rfind(b"PK\x01\x02")
    data[central + 8] |= 0x01
    path = tmp_path / "a.xlsx"
    path.write_bytes(bytes(data))
    with pytest.raises(IngestError, match="encrypted"):
        BuiltinScanner().scan(path, "xlsx")
