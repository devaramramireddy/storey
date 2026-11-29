"""Column naming and type inference from text samples."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from storey_ingest.schema import ColumnType

MAX_NAME = 63

_INT = re.compile(r"^[+-]?(0|[1-9]\d*)$")
_LEADING_ZERO = re.compile(r"^[+-]?0\d")
_DEC = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$")
_SLASH_DATE = re.compile(r"^(\d{1,2})([/-])(\d{1,2})\2(\d{4})$")
_BOOL = {"true", "false", "yes", "no"}


@dataclass
class InferResult:
    type: ColumnType
    format: str | None = None
    warnings: list[str] = field(default_factory=list)


def safe_column_names(raw: Sequence[str | None]) -> list[str]:
    """Trimmed, whitespace-collapsed, non-empty, unique (case-insensitive), max 63 chars."""
    names: list[str] = []
    seen: set[str] = set()
    for i, value in enumerate(raw, start=1):
        base = " ".join((value or "").split())[:MAX_NAME] or f"column_{i}"
        name, n = base, 1
        while name.lower() in seen:
            n += 1
            suffix = f"_{n}"
            name = base[: MAX_NAME - len(suffix)] + suffix
        seen.add(name.lower())
        names.append(name)
    return names


def _slash_format(values: list[str]) -> InferResult | None:
    matches = [_SLASH_DATE.match(v) for v in values]
    if not all(matches):
        return None
    sep = matches[0].group(2) if matches[0] else "/"
    firsts = [int(m.group(1)) for m in matches if m]
    seconds = [int(m.group(3)) for m in matches if m]
    if max(firsts) > 31 or max(seconds) > 31:
        return None
    if max(firsts) > 12 and max(seconds) <= 12:
        return InferResult("date", f"%d{sep}%m{sep}%Y")
    if max(seconds) > 12 and max(firsts) <= 12:
        return InferResult("date", f"%m{sep}%d{sep}%Y")
    if max(firsts) <= 12 and max(seconds) <= 12:
        return InferResult(
            "date",
            f"%d{sep}%m{sep}%Y",
            ["Dates could be day/month or month/day; assumed day/month (UAE format)"],
        )
    return None


def infer_type(values: list[str | None]) -> InferResult:
    present = [v.strip() for v in values if v is not None and v.strip() != ""]
    if not present:
        return InferResult("string")
    if all(v.lower() in _BOOL for v in present):
        return InferResult("boolean")
    if all(_DEC.match(v) for v in present):
        if any(_LEADING_ZERO.match(v) for v in present):
            return InferResult("string")  # identifiers such as "007" or phone numbers
        if all(_INT.match(v) for v in present):
            return InferResult("integer")
        return InferResult("decimal")
    if all(_ISO_DATE.match(v) for v in present):
        return InferResult("date", "%Y-%m-%d")
    if all(_ISO_DATE.match(v) or _ISO_DATETIME.match(v) for v in present):
        return InferResult("datetime")
    if (slash := _slash_format(present)) is not None:
        return slash
    numeric = sum(1 for v in present if _DEC.match(v))
    if 0 < numeric < len(present):
        return InferResult("string", warnings=["Mixed numbers and text: kept as text"])
    return InferResult("string")
