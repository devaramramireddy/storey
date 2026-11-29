"""PII detection for tabular columns: header rules plus validated value patterns (ADR 0014).

Runs locally; nothing leaves the worker.
"""

import ipaddress
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

import phonenumbers

from storey_privacy.levels import DEFAULT_LEVEL, PII_LEVEL, Level, PiiType

THRESHOLD = 0.8
Confidence = Literal["high", "medium", "none"]


@dataclass
class Detection:
    level: Level
    pii_type: PiiType | None
    quasi_identifier: bool
    confidence: Confidence
    reasons: list[str] = field(default_factory=list)


# --- header rules ------------------------------------------------------------

_PERSON_WORDS = {
    "full",
    "first",
    "last",
    "given",
    "family",
    "middle",
    "customer",
    "buyer",
    "owner",
    "client",
    "contact",
    "tenant",
    "agent",
    "person",
    "employee",
    "seller",
    "landlord",
    "investor",
    "lead",
    "user",
    "applicant",
}
_HEADER_PHRASES: list[tuple[PiiType, tuple[str, ...]]] = [
    ("national_id", ("emirates id", "national id", "eid", "id card", "identity number")),
    ("passport", ("passport",)),
    ("iban", ("iban",)),
    ("credit_card", ("credit card", "card number", "card no", "debit card")),
    ("email", ("email", "e mail", "mail address")),
    ("phone", ("phone", "mobile", "tel", "telephone", "contact number", "whatsapp", "cell")),
    ("date_of_birth", ("dob", "date of birth", "birth date", "birthdate", "birthday")),
    ("address", ("address", "street", "po box")),
    ("ip_address", ("ip", "ip address")),
]
# Matched after normalise_arabic(): ة→ه, أإآ→ا, ى→ي, ھ→ه, no diacritics or tatweel.
_ARABIC: list[tuple[PiiType, tuple[str, ...]]] = [
    ("national_id", ("هويه",)),
    ("passport", ("جواز",)),
    ("email", ("بريد", "الكتروني")),
    ("phone", ("هاتف", "جوال", "موبايل")),
    ("date_of_birth", ("الميلاد",)),
    ("address", ("عنوان",)),
    ("name", ("اسم",)),
]
_QUASI = {"nationality", "gender", "sex", "age"}
_QUASI_AR = ("الجنسيه", "الجنس", "العمر")
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ھ": "ه"})
_AR_STRIP = re.compile(r"[\u064B-\u065F\u0670\u0640]")  # diacritics and tatweel


def normalise_arabic(text: str) -> str:
    return _AR_STRIP.sub("", text).translate(_AR_FOLD)


def _tokens(header: str) -> list[str]:
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", header)  # camelCase
    return re.sub(r"[\W_]+", " ", spaced.lower()).split()


def _has_phrase(tokens: list[str], phrase: str) -> bool:
    words = phrase.split()
    return any(tokens[i : i + len(words)] == words for i in range(len(tokens)))


def header_pii(header: str) -> PiiType | None:
    tokens = _tokens(header)
    for pii, phrases in _HEADER_PHRASES:
        if any(_has_phrase(tokens, p) for p in phrases):
            return pii
    if ("name" in tokens and _PERSON_WORDS & set(tokens)) or "surname" in tokens:
        return "name"
    if tokens and set(tokens) <= _PERSON_WORDS:  # "Buyer", "Owner", "Tenant"
        return "name"
    arabic = normalise_arabic(header)
    for pii, words in _ARABIC:
        if any(w in arabic for w in words):
            return pii
    return None


def header_quasi(header: str) -> bool:
    arabic = normalise_arabic(header)
    return bool(_QUASI & set(_tokens(header))) or any(w in arabic for w in _QUASI_AR)


# --- value validators --------------------------------------------------------

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_IBAN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")
_CARD_PREFIX = re.compile(r"^(4|5[1-5]|2[2-7]|3[47]|6011|65)")


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
    return total % 10 == 0


def _digits(value: str) -> str:
    return re.sub(r"[\s-]", "", value)


def is_emirates_id(value: str) -> bool:
    d = _digits(value)
    return len(d) == 15 and d.isdigit() and d.startswith("784") and luhn_ok(d)


def is_credit_card(value: str) -> bool:
    d = _digits(value)
    return 13 <= len(d) <= 19 and d.isdigit() and bool(_CARD_PREFIX.match(d)) and luhn_ok(d)


def is_iban(value: str) -> bool:
    v = value.replace(" ", "").upper()
    if not _IBAN.match(v):
        return False
    rearranged = v[4:] + v[:4]
    return int("".join(str(int(ch, 36)) for ch in rearranged)) % 97 == 1


def is_email(value: str) -> bool:
    return bool(_EMAIL.match(value))


def is_ip(value: str) -> bool:
    if not re.match(r"^[0-9a-fA-F:.]+$", value) or ("." not in value and ":" not in value):
        return False
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def is_phone(value: str) -> bool:
    # Bare digit strings are usually amounts or codes; phones carry +, 0, spaces or dashes.
    if value.isdigit() and not value.startswith("0"):
        return False
    if not re.match(r"^[+\d][\d\s()\-.]{6,}$", value):
        return False
    try:
        return phonenumbers.is_valid_number(phonenumbers.parse(value, "AE"))
    except phonenumbers.NumberParseException:
        return False


_VALUE_CHECKS: list[tuple[PiiType, Callable[[str], bool]]] = [
    ("national_id", is_emirates_id),
    ("credit_card", is_credit_card),
    ("iban", is_iban),
    ("email", is_email),
    ("ip_address", is_ip),
    ("phone", is_phone),
]


def value_pii(values: Sequence[str]) -> PiiType | None:
    if not values:
        return None
    for pii, check in _VALUE_CHECKS:
        if sum(1 for v in values if check(v)) >= THRESHOLD * len(values):
            return pii
    return None


def detect_column(name: str, values: Sequence[str | None]) -> Detection:
    present = [v.strip() for v in values if v is not None and v.strip()][:1000]
    by_header = header_pii(name)
    by_values = value_pii(present)
    if by_values is not None:
        reasons = [f"Values look like {by_values.replace('_', ' ')}"]
        if by_header == by_values:
            reasons.append("Column name agrees")
        return Detection(PII_LEVEL[by_values], by_values, False, "high", reasons)
    if by_header is not None:
        reason = f"Column name suggests {by_header.replace('_', ' ')}"
        return Detection(PII_LEVEL[by_header], by_header, False, "medium", [reason])
    if header_quasi(name):
        reason = "Can help identify people when combined with other columns"
        return Detection(DEFAULT_LEVEL, None, True, "none", [reason])
    return Detection(DEFAULT_LEVEL, None, False, "none", [])
