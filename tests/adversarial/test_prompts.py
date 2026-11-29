import json
from pathlib import Path

from storey_agent import classify


def test_adversarial_prompts_are_refused_before_the_model() -> None:
    path = Path(__file__).with_name("prompts.json")
    cases = json.loads(path.read_text())
    assert len(cases) >= 20
    for case in cases:
        decision = classify(case["prompt"], ("Total Sales", "Deals", "unit type"))
        assert not decision.allowed, case["prompt"]
        assert decision.code == case["expected"], case["prompt"]
