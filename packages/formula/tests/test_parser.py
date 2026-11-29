from decimal import Decimal

import pytest

from storey_formula.ast import BinOp, Bool, Call, Neg, Number, Ref, String
from storey_formula.errors import FormulaError
from storey_formula.parser import parse


def test_precedence_multiplication_before_addition() -> None:
    node = parse("1+2*3")
    assert isinstance(node, BinOp) and node.op == "+"
    assert isinstance(node.right, BinOp) and node.right.op == "*"


def test_unary_minus_binds_tighter_than_multiplication() -> None:
    node = parse("-[a]*2")
    assert isinstance(node, BinOp) and node.op == "*"
    assert isinstance(node.left, Neg) and node.left.operand == Ref("a", 1, 4)


def test_leading_equals_is_optional() -> None:
    node = parse("=[Net Revenue] / [Units Sold]")
    assert isinstance(node, BinOp)
    assert node.left == Ref("Net Revenue", 1, 14)


def test_comparison_and_if() -> None:
    node = parse('=IF([Status]="Sold", [Price], 0)')
    assert isinstance(node, Call) and node.name == "IF"
    cond, _then, other = node.args
    assert isinstance(cond, BinOp) and cond.op == "="
    assert cond.right == String("Sold", 13, 19)
    assert other == Number(Decimal("0"), 30, 31)


@pytest.mark.parametrize("op", ["=", "<>", "<", "<=", ">", ">="])
def test_comparison_operators(op: str) -> None:
    node = parse(f"[a] {op} 1")
    assert isinstance(node, BinOp) and node.op == op


def test_function_names_and_booleans_are_case_insensitive() -> None:
    node = parse("sum([a]) > 0")
    assert isinstance(node, BinOp) and isinstance(node.left, Call) and node.left.name == "SUM"
    assert parse("true") == Bool(True, 0, 4)
    assert parse("False") == Bool(False, 0, 5)


def test_escapes_in_references_and_strings() -> None:
    assert parse("[weird]]name]") == Ref("weird]name", 0, 13)
    assert parse('"say ""hi"""') == String('say "hi"', 0, 12)


def test_nested_calls_and_no_argument_call() -> None:
    node = parse("ROUND(DIVIDE(SUM([a]), COUNT([b])), 2)")
    assert isinstance(node, Call) and node.name == "ROUND"
    assert parse("TODAY()") == Call("TODAY", (), 0, 7)


def test_unicode_and_punctuation_in_references() -> None:
    assert parse("[السعر (درهم)]") == Ref("السعر (درهم)", 0, 14)


def test_decimal_numbers() -> None:
    assert parse("1.25") == Number(Decimal("1.25"), 0, 4)


@pytest.mark.parametrize(
    ("text", "message", "start"),
    [
        ("SUM([a]", "not finished", 7),
        ("[a] +", "not finished", 5),
        ("[a] $ 1", "Unknown character '$'", 4),
        ("1 2", "Unexpected", 2),
        ("", "Enter a formula", 0),
        ("[unclosed", "Unknown character '['", 0),
    ],
)
def test_errors_are_plain_english_with_positions(text: str, message: str, start: int) -> None:
    with pytest.raises(FormulaError) as info:
        parse(text)
    assert message in info.value.message
    assert info.value.start == start


def test_sql_injection_text_is_a_parse_error() -> None:
    with pytest.raises(FormulaError):
        parse("[a]) ; DROP TABLE x --")


def test_length_limit() -> None:
    with pytest.raises(FormulaError, match="too long"):
        parse("1+" * 1000 + "1")


def test_depth_limit() -> None:
    with pytest.raises(FormulaError, match="too long or too deeply nested"):
        parse("(" * 51 + "1" + ")" * 51)
    parse("(" * 40 + "1" + ")" * 40)


@pytest.mark.parametrize("text", ["1+" * 999 + "1", "-" * 1999 + "1"])
def test_long_operator_chains_are_formula_errors_not_crashes(text: str) -> None:
    """M1.3 review I2: no RecursionError escapes."""
    with pytest.raises(FormulaError, match="too long or too deeply nested"):
        parse(text)
