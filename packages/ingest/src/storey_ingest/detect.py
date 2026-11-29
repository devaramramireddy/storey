"""Work out a file's format from its extension and its first bytes."""

from pathlib import Path

from storey_ingest.schema import FileFormat, IngestError

_EXTENSIONS: dict[str, FileFormat] = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".xlsx": "xlsx",
    ".parquet": "parquet",
}
ZIP_MAGIC = b"PK\x03\x04"
PARQUET_MAGIC = b"PAR1"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def detect_format(path: Path, filename: str) -> FileFormat:
    ext = Path(filename).suffix.lower()
    if ext == ".xls":
        raise IngestError("Old .xls files are not supported. Please save it as .xlsx and retry.")
    if ext in (".xlsm", ".xlsb"):
        raise IngestError("Macro-enabled Excel files are not supported. Save as .xlsx.")
    if ext not in _EXTENSIONS:
        raise IngestError(
            f"{ext or 'This'} files are not supported. Upload CSV, TSV, Excel (.xlsx) or Parquet."
        )
    size = path.stat().st_size
    if size == 0:
        raise IngestError("The file is empty")
    fmt = _EXTENSIONS[ext]
    with path.open("rb") as f:
        head = f.read(8192)
        f.seek(max(0, size - 4))
        tail = f.read(4)

    if fmt == "xlsx":
        if head.startswith(OLE_MAGIC):
            raise IngestError(
                "This Excel file is password-protected or in an old format. "
                "Remove the password, save it as .xlsx and retry."
            )
        if not head.startswith(ZIP_MAGIC):
            raise IngestError("The file content does not match its .xlsx extension.")
    elif fmt == "parquet":
        if not (head.startswith(PARQUET_MAGIC) and tail == PARQUET_MAGIC):
            raise IngestError("The file content does not match its .parquet extension.")
    else:
        if head.startswith(ZIP_MAGIC):
            raise IngestError(
                f"This file looks like an Excel workbook but is named {ext}. "
                "Rename it to .xlsx and retry."
            )
        if b"\x00" in head:
            raise IngestError(f"The file content does not match its {ext} extension.")
    return fmt
