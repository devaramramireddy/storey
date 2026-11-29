import csv
from pathlib import Path

import pytest

from storey_privacy.detect import detect_column
from storey_privacy.levels import level_rank

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"


def luhn_digit(digits: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
    return str((10 - total % 10) % 10)


def emirates_id(serial: int) -> str:
    body = f"7841985{serial:07d}"
    return f"784-1985-{serial:07d}-{luhn_digit(body)}"


def column(name: str) -> list[str]:
    with (SAMPLES / f"{name.split('.')[0]}.csv").open() as f:
        return [row[name.split(".")[1]] for row in csv.DictReader(f)][:500]


def test_levels_are_ordered() -> None:
    assert level_rank("public") < level_rank("internal") < level_rank("confidential")
    assert level_rank("confidential") < level_rank("restricted")


@pytest.mark.parametrize(
    ("name", "values", "pii", "level"),
    [
        ("contact", ["a@example.com", "b.c@example.org"], "email", "confidential"),
        ("mobile", ["+971 50 123 4567", "+971 55 765 4321"], "phone", "confidential"),
        ("x", [emirates_id(i) for i in range(1, 6)], "national_id", "restricted"),
        ("x", ["AE070331234567890123456", "GB82WEST12345698765432"], "iban", "restricted"),
        ("x", ["4111111111111111", "5500 0000 0000 0004"], "credit_card", "restricted"),
        ("x", ["192.168.1.10", "10.0.0.1", "2001:db8::1"], "ip_address", "confidential"),
    ],
)
def test_value_detectors(name: str, values: list[str], pii: str, level: str) -> None:
    result = detect_column(name, values)
    assert (result.pii_type, result.level) == (pii, level)


def test_header_and_values_give_high_confidence() -> None:
    assert detect_column("email", ["a@example.com"]).confidence == "high"


def test_header_only_gives_medium_confidence() -> None:
    result = detect_column("Full Name", ["Aisha Rahman", "Omar Haddad"])
    assert (result.pii_type, result.level, result.confidence) == ("name", "confidential", "medium")


@pytest.mark.parametrize(
    ("name", "pii"),
    [
        ("Date of birth", "date_of_birth"),
        ("DOB", "date_of_birth"),
        ("Street address", "address"),
        ("passport_no", "passport"),
        ("Emirates ID", "national_id"),
        ("buyer_name", "name"),
        ("الاسم", "name"),
        ("البريد الإلكتروني", "email"),
        ("رقم الهاتف", "phone"),
    ],
)
def test_header_detectors(name: str, pii: str) -> None:
    assert detect_column(name, ["x", "y"]).pii_type == pii


@pytest.mark.parametrize(
    "values",
    [
        ["4111111111111112", "5500000000000005"],  # Luhn fails
        ["AE070331234567890123450"],  # mod-97 fails
        ["784-1985-1234567-0", "784-1985-7654321-0"],  # Emirates ID check digit wrong
        ["1250000", "980000", "4300000"],  # prices
        ["2026-01-31", "2025-12-01"],  # dates
        ["T000001", "T000002"],  # row ids
    ],
)
def test_non_pii_values_are_not_flagged(values: list[str]) -> None:
    result = detect_column("value", values)
    assert result.pii_type is None
    assert result.level == "internal"


def test_threshold_is_80_percent() -> None:
    emails = [f"u{i}@example.com" for i in range(8)]
    assert detect_column("v", [*emails, "x", "y"]).pii_type == "email"  # 80%
    assert detect_column("v", [*emails[:7], "x", "y", "z"]).pii_type is None  # 70%


def test_empty_column_is_internal() -> None:
    result = detect_column("notes", [None, "", None])
    assert (result.level, result.pii_type, result.quasi_identifier) == ("internal", None, False)


def test_sample_leads_columns() -> None:
    assert detect_column("full_name", column("leads.full_name")).pii_type == "name"
    email = detect_column("email", column("leads.email"))
    assert (email.pii_type, email.confidence) == ("email", "high")
    phone = detect_column("phone", column("leads.phone"))
    assert (phone.pii_type, phone.level) == ("phone", "confidential")
    assert detect_column("lead_id", column("leads.lead_id")).pii_type is None


def test_nationality_is_a_quasi_identifier() -> None:
    result = detect_column("buyer_nationality", column("transactions.buyer_nationality"))
    assert (result.level, result.pii_type, result.quasi_identifier) == ("internal", None, True)


def test_price_column_is_internal() -> None:
    result = detect_column("price_aed", column("transactions.price_aed"))
    assert (result.level, result.pii_type) == ("internal", None)


@pytest.mark.parametrize(
    ("name", "pii"),
    [
        ("الإسم", "name"),
        ("إسم العميل", "name"),
        ("بريد إلكتروني", "email"),
        ("رقم الهويه", "national_id"),
        ("ھاتف", "phone"),
        ("الاسـم", "name"),  # tatweel
    ],
)
def test_arabic_spelling_variants(name: str, pii: str) -> None:
    assert detect_column(name, ["x"]).pii_type == pii


@pytest.mark.parametrize("name", ["Buyer", "Owner", "Tenant", "Landlord", "Contact", "Agent"])
def test_person_word_headers_are_names(name: str) -> None:
    result = detect_column(name, ["Aisha Rahman", "Omar Haddad"])
    assert (result.pii_type, result.confidence) == ("name", "medium")


def test_person_word_with_other_words_is_not_a_name() -> None:
    assert detect_column("Buyer nationality", ["India"]).pii_type is None
    assert detect_column("Owner count", ["3"]).pii_type is None
