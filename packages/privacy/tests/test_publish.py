from storey_privacy.publish import ColumnPolicy, FieldUse, check

DS = "d1"


def policy(
    classification: str = "internal",
    pii: str | None = None,
    detected: str | None = None,
    reviewed: bool = True,
    source: str = "detected",
) -> ColumnPolicy:
    return ColumnPolicy(classification, pii, detected, reviewed, source)


def issues(uses: list[FieldUse], policies: dict[tuple[str, str], ColumnPolicy]) -> list[str]:
    return [i.message for i in check(uses, policies)]


def test_exposed_email_blocks() -> None:
    out = issues(
        [FieldUse(DS, "email", True, "b1")],
        {(DS, "email"): policy("confidential", "email", "email")},
    )
    assert len(out) == 1 and "personal data" in out[0]


def test_counting_emails_is_aggregated_and_allowed() -> None:
    assert (
        issues(
            [FieldUse(DS, "email", False, "k1")],
            {(DS, "email"): policy("confidential", "email", "email")},
        )
        == []
    )


def test_missing_classification_blocks_when_exposed_only() -> None:
    assert issues([FieldUse(DS, "x", True, "b1")], {}) != []
    assert issues([FieldUse(DS, "x", False, "k1")], {}) == []


def test_unreviewed_blocks_either_way() -> None:
    p = {(DS, "notes"): policy(reviewed=False)}
    assert (
        "Review the sensitivity of [notes] first"
        in issues([FieldUse(DS, "notes", False, "k1")], p)[0]
    )


def test_restricted_blocks_when_exposed_allowed_when_aggregated() -> None:
    p = {(DS, "eid"): policy("restricted", "national_id", "national_id")}
    assert issues([FieldUse(DS, "eid", True, "t1")], p) != []
    assert issues([FieldUse(DS, "eid", False, "k1")], p) == []


def test_confidential_without_pii_can_be_shown() -> None:
    assert (
        issues([FieldUse(DS, "price", True, "b1")], {(DS, "price"): policy("confidential")}) == []
    )


def test_detected_pii_still_counts_unless_user_cleared_it() -> None:
    detected_only = {(DS, "name"): policy("internal", None, "name")}
    assert issues([FieldUse(DS, "name", True, "b1")], detected_only) != []
    cleared = {(DS, "name"): policy("internal", None, "name", source="user")}
    assert issues([FieldUse(DS, "name", True, "b1")], cleared) == []


def test_case_insensitive_and_deduplicated() -> None:
    p = {(DS, "email"): policy("confidential", "email", "email")}
    uses = [FieldUse(DS, "Email", True, "b1"), FieldUse(DS, "email", True, "b1")]
    assert len(check(uses, p)) == 1


def test_issues_name_the_dataset_to_fix() -> None:
    [issue] = check([FieldUse(DS, "email", True, "b1")], {(DS, "email"): policy("restricted")})
    assert issue.dataset_id == DS
