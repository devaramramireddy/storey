"""Classification levels and PII types (ING-5)."""

from typing import Literal

Level = Literal["public", "internal", "confidential", "restricted"]
LEVELS: tuple[Level, ...] = ("public", "internal", "confidential", "restricted")

PiiType = Literal[
    "name",
    "email",
    "phone",
    "national_id",
    "passport",
    "iban",
    "credit_card",
    "address",
    "date_of_birth",
    "ip_address",
]
PII_TYPES: tuple[PiiType, ...] = (
    "name",
    "email",
    "phone",
    "national_id",
    "passport",
    "iban",
    "credit_card",
    "address",
    "date_of_birth",
    "ip_address",
)

PII_LEVEL: dict[PiiType, Level] = {
    "national_id": "restricted",
    "passport": "restricted",
    "iban": "restricted",
    "credit_card": "restricted",
    "name": "confidential",
    "email": "confidential",
    "phone": "confidential",
    "address": "confidential",
    "date_of_birth": "confidential",
    "ip_address": "confidential",
}

DEFAULT_LEVEL: Level = "internal"


def level_rank(level: str) -> int:
    return LEVELS.index(level)  # type: ignore[arg-type]
