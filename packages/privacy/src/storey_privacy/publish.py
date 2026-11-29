"""Publish-time privacy check (PUB-3, ADR 0015, ADR 0016).

A field is *exposed* when its values appear in the output (dimension, table row,
filter). A field is *aggregated* when it is only used inside an aggregate.
"""

from dataclasses import dataclass

from storey_privacy.levels import PII_TYPES

PII_LABELS: dict[str, str] = {p: p.replace("_", " ") for p in PII_TYPES}


@dataclass(frozen=True)
class FieldUse:
    dataset_id: str
    column: str
    exposed: bool
    widget_id: str


@dataclass(frozen=True)
class ColumnPolicy:
    classification: str
    pii_type: str | None
    detected_pii_type: str | None
    reviewed: bool
    source: str = "detected"  # "user" when someone set it explicitly (audited)

    @property
    def effective_pii(self) -> str | None:
        """A user's audited choice wins; otherwise detection still counts (ADR 0015)."""
        if self.source == "user":
            return self.pii_type
        return self.pii_type or self.detected_pii_type


@dataclass(frozen=True)
class Issue:
    widget_id: str
    column: str
    message: str
    blocking: bool = True
    dataset_id: str = ""


def check(uses: list[FieldUse], policies: dict[tuple[str, str], ColumnPolicy]) -> list[Issue]:
    issues: dict[tuple[str, str], Issue] = {}

    def add(use: FieldUse, message: str) -> None:
        issues.setdefault(
            (use.widget_id, use.column.lower()),
            Issue(use.widget_id, use.column, message, dataset_id=use.dataset_id),
        )

    for use in uses:
        policy = policies.get((use.dataset_id, use.column.lower()))
        if policy is None:
            if use.exposed:
                add(
                    use,
                    f"[{use.column}] has no sensitivity set, so it can't be shown. "
                    "Review it first.",
                )
            continue
        if not policy.reviewed:
            add(use, f"Review the sensitivity of [{use.column}] first.")
            continue
        if not use.exposed:
            continue  # aggregated away
        if policy.classification == "restricted":
            add(use, f"[{use.column}] is restricted, so its values can't be published.")
            continue
        pii = policy.effective_pii
        if pii:
            label = PII_LABELS.get(pii, pii)
            add(
                use,
                f"[{use.column}] holds personal data ({label}), so its values can't be shown. "
                "Use it only inside a count or remove it.",
            )
    return list(issues.values())


__all__ = ["ColumnPolicy", "FieldUse", "Issue", "check"]
