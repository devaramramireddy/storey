"""Type-check a formula and decide whether it is a calculated column or a measure (FRM-2)."""

import difflib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from storey_formula.ast import BinOp, Bool, Call, Neg, Node, Number, Ref, String
from storey_formula.errors import FormulaError
from storey_formula.functions import FUNCTIONS, TYPE_WORDS, Call_, FType, is_date, same_family

Kind = Literal["column", "measure"]


@dataclass(frozen=True)
class Field:
    name: str
    kind: Kind
    type: FType


Schema = Callable[[str], Field | None]


@dataclass
class Checked:
    kind: Kind
    type: FType
    columns: set[str] = field(default_factory=set)
    measures: set[str] = field(default_factory=set)


def _arity_message(name: str, low: int, high: int | None) -> str:
    if high == 0:
        return f"{name} takes no values: {name}()"
    if high == low:
        return f"{name} needs {low} {'value' if low == 1 else 'values'}"
    if high is None:
        return f"{name} needs at least {low} {'value' if low == 1 else 'values'}"
    return f"{name} needs {low} to {high} values"


def _is_measure(node: Node, schema: Schema) -> bool:
    if isinstance(node, Ref):
        found = schema(node.name)
        return found is not None and found.kind == "measure"
    if isinstance(node, Call):
        fn = FUNCTIONS.get(node.name)
        if fn is not None and fn.aggregate(len(node.args)):
            return True
        return any(_is_measure(a, schema) for a in node.args)
    if isinstance(node, BinOp):
        return _is_measure(node.left, schema) or _is_measure(node.right, schema)
    if isinstance(node, Neg):
        return _is_measure(node.operand, schema)
    return False


class _Checker:
    def __init__(self, schema: Schema, measure: bool) -> None:
        self.schema = schema
        self.measure = measure
        self.columns: set[str] = set()
        self.measures: set[str] = set()

    def visit(self, node: Node, in_aggregate: bool) -> FType:
        if isinstance(node, Number):
            return "number"
        if isinstance(node, String):
            return "string"
        if isinstance(node, Bool):
            return "boolean"
        if isinstance(node, Ref):
            return self.ref(node, in_aggregate)
        if isinstance(node, Neg):
            if self.visit(node.operand, in_aggregate) != "number":
                raise FormulaError("'-' needs a number", node.start, node.end)
            return "number"
        if isinstance(node, BinOp):
            return self.binop(node, in_aggregate)
        return self.call(node, in_aggregate)

    def ref(self, node: Ref, in_aggregate: bool) -> FType:
        found = self.schema(node.name)
        if found is None:
            raise FormulaError(
                f"There is no column or measure called [{node.name}]", node.start, node.end
            )
        if found.kind == "measure":
            if in_aggregate:
                raise FormulaError(
                    f"[{found.name}] is a measure; it is already a total, so it can't go "
                    "inside SUM, AVERAGE or another aggregate",
                    node.start,
                    node.end,
                )
            self.measures.add(found.name)
        else:
            if self.measure and not in_aggregate:
                raise FormulaError(
                    f"[{found.name}] is a column; in a measure wrap it in an aggregate "
                    f"such as SUM([{found.name}])",
                    node.start,
                    node.end,
                )
            self.columns.add(found.name)
        return found.type

    def binop(self, node: BinOp, in_aggregate: bool) -> FType:
        left = self.visit(node.left, in_aggregate)
        right = self.visit(node.right, in_aggregate)
        if node.op in ("+", "-", "*", "/"):
            if left != "number" or right != "number":
                raise FormulaError(
                    f"'{node.op}' needs numbers on both sides, not {TYPE_WORDS[left]} "
                    f"and {TYPE_WORDS[right]}",
                    node.start,
                    node.end,
                )
            return "number"
        if not same_family(left, right):
            raise FormulaError(
                f"Can't compare {TYPE_WORDS[left]} with {TYPE_WORDS[right]}",
                node.start,
                node.end,
            )
        return "boolean"

    def call(self, node: Call, in_aggregate: bool) -> FType:
        fn = FUNCTIONS.get(node.name)
        if fn is None:
            close = difflib.get_close_matches(node.name, FUNCTIONS, n=1)
            hint = f" Did you mean {close[0]}?" if close else ""
            raise FormulaError(f"{node.name} is not a function.{hint}", node.start, node.end)
        count = len(node.args)
        if count < fn.min_args or (fn.max_args is not None and count > fn.max_args):
            raise FormulaError(
                _arity_message(fn.name, fn.min_args, fn.max_args), node.start, node.end
            )
        aggregate = fn.aggregate(count)
        if aggregate and in_aggregate:
            raise FormulaError(f"{fn.name} can't go inside another aggregate", node.start, node.end)
        types = [self.visit(a, in_aggregate or aggregate) for a in node.args]
        return fn.check(Call_(node.name, node.args, node.start, node.end), types)


def check(node: Node, schema: Schema) -> Checked:
    measure = _is_measure(node, schema)
    checker = _Checker(schema, measure)
    result_type = checker.visit(node, in_aggregate=False)
    return Checked(
        kind="measure" if measure else "column",
        type=result_type,
        columns=checker.columns,
        measures=checker.measures,
    )


__all__ = ["Checked", "FType", "Field", "Schema", "check", "is_date"]
