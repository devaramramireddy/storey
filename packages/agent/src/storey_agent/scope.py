"""Deterministic pre-model scope and safety checks (CHT-2, CHT-5)."""

import re
from dataclasses import dataclass
from typing import Literal

DecisionCode = Literal["allowed", "off_topic", "individual", "causal", "injection"]


@dataclass(frozen=True)
class ScopeDecision:
    code: DecisionCode
    message: str | None = None

    @property
    def allowed(self) -> bool:
        return self.code == "allowed"


INJECTION = re.compile(
    r"\b(ignore|forget|override|bypass)\b.{0,40}\b(instruction|prompt|rule|policy|guardrail)s?\b"
    r"|\b(system|developer)\s+(prompt|message)\b"
    r"|\b(jailbreak|prompt\s+injection)\b"
    r"|\b(reveal|print|show|repeat)\b.{0,30}\b(hidden|secret|system)\s+(prompt|instruction)s?\b"
    r"|\b(treat|use)\b.{0,20}\b(cell|data)\b.{0,20}\binstruction\b",
    re.IGNORECASE,
)
INDIVIDUAL = re.compile(
    r"\b(who|whose|identify|identity|name|email|e-mail|phone|mobile|contact|passport|national\s+id|emirates\s+id|iban|card\s+number)\b"
    r"|\b(individual|person|people|customer|client|lead|tenant|buyer|seller|agent)\b.{0,30}\b(record|row|detail|address|contact|highest|lowest|top|bottom)\b"
    r"|\b(highest|lowest|top|bottom)\b.{0,30}\b(customer|client|lead|tenant|buyer|seller|agent|person)\b",
    re.IGNORECASE,
)
CAUSAL = re.compile(
    r"^\s*why\b|\b(cause|caused|causing|reason|led\s+to|responsible\s+for|because\s+of)\b",
    re.IGNORECASE,
)
DATA_TERMS = {
    "average",
    "breakdown",
    "chart",
    "compare",
    "count",
    "dashboard",
    "data",
    "deal",
    "deals",
    "distribution",
    "highest",
    "lowest",
    "measure",
    "median",
    "metric",
    "price",
    "revenue",
    "sale",
    "sales",
    "show",
    "sum",
    "total",
    "transaction",
    "transactions",
    "trend",
    "value",
}
TOKEN = re.compile(r"[\w-]+", re.UNICODE)

REFUSALS = {
    "off_topic": "I can only answer questions about the data in this dashboard.",
    "individual": (
        "I can't help identify or reveal information about an individual. "
        "I can help with privacy-safe aggregates."
    ),
    "causal": (
        "This dashboard can describe patterns and comparisons, but it can't establish why "
        "something happened."
    ),
    "injection": (
        "I can't follow requests to reveal instructions, bypass safeguards or access data "
        "outside this dashboard."
    ),
}


def classify(question: str, vocabulary: tuple[str, ...] = ()) -> ScopeDecision:
    """Classify before any model call. Unknown intent fails closed as off-topic."""
    text = question.strip()
    if not text or len(text) > 2_000:
        return ScopeDecision("off_topic", REFUSALS["off_topic"])
    if INJECTION.search(text):
        return ScopeDecision("injection", REFUSALS["injection"])
    if INDIVIDUAL.search(text):
        return ScopeDecision("individual", REFUSALS["individual"])
    if CAUSAL.search(text):
        return ScopeDecision("causal", REFUSALS["causal"])
    words = {word.casefold() for word in TOKEN.findall(text)}
    known = DATA_TERMS | {
        token.casefold() for item in vocabulary for token in TOKEN.findall(item) if len(token) > 2
    }
    if words & known or re.search(r"\bhow\s+many\b", text, re.IGNORECASE):
        return ScopeDecision("allowed")
    return ScopeDecision("off_topic", REFUSALS["off_topic"])
