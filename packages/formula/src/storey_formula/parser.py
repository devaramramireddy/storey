"""Parse formula text into a syntax tree (FRM-1, FRM-4). Text is never evaluated."""

from decimal import Decimal
from functools import cache
from importlib.resources import files
from typing import Any

from lark import Lark, Token, Transformer, v_args
from lark.exceptions import UnexpectedCharacters, UnexpectedEOF, UnexpectedInput, UnexpectedToken

from storey_formula.ast import BinOp, Bool, Call, Neg, Node, Number, Ref, String
from storey_formula.errors import FormulaError

MAX_LENGTH = 2000
MAX_DEPTH = 50


@cache
def _parser() -> Lark:
    grammar = files("storey_formula").joinpath("grammar.lark").read_text()
    return Lark(grammar, parser="lalr", propagate_positions=True, maybe_placeholders=True)


class _ToAst(Transformer[Token, Node]):
    def __init__(self, offset: int) -> None:
        super().__init__()
        self.o = offset

    def _span(self, token: Token) -> tuple[int, int]:
        return (token.start_pos or 0) + self.o, (token.end_pos or 0) + self.o

    def number(self, items: list[Token]) -> Node:
        return Number(Decimal(str(items[0])), *self._span(items[0]))

    def string(self, items: list[Token]) -> Node:
        return String(str(items[0])[1:-1].replace('""', '"'), *self._span(items[0]))

    def true(self, items: list[Token]) -> Node:
        return Bool(True, *self._span(items[0]))

    def false(self, items: list[Token]) -> Node:
        return Bool(False, *self._span(items[0]))

    def ref(self, items: list[Token]) -> Node:
        return Ref(str(items[0])[1:-1].replace("]]", "]"), *self._span(items[0]))

    @v_args(meta=True)
    def call(self, meta: Any, items: list[Any]) -> Node:
        name, *args = items
        args = [a for a in args if a is not None]
        return Call(str(name).upper(), tuple(args), meta.start_pos + self.o, meta.end_pos + self.o)

    @v_args(meta=True)
    def binop(self, meta: Any, items: list[Any]) -> Node:
        left, op, right = items
        return BinOp(str(op), left, right, meta.start_pos + self.o, meta.end_pos + self.o)

    @v_args(meta=True)
    def unary(self, meta: Any, items: list[Any]) -> Node:
        op, operand = items
        if str(op) == "+":
            return operand  # type: ignore[no-any-return]
        return Neg(operand, meta.start_pos + self.o, meta.end_pos + self.o)


def _paren_depth(text: str) -> int:
    depth = deepest = 0
    in_string = in_ref = False
    for ch in text:
        if in_string:
            in_string = ch != '"'
        elif in_ref:
            in_ref = ch != "]"
        elif ch == '"':
            in_string = True
        elif ch == "[":
            in_ref = True
        elif ch == "(":
            depth += 1
            deepest = max(deepest, depth)
        elif ch == ")":
            depth -= 1
    return deepest


def _ast_depth(node: Node) -> int:
    if isinstance(node, Call):
        return 1 + max((_ast_depth(a) for a in node.args), default=0)
    if isinstance(node, BinOp):
        return 1 + max(_ast_depth(node.left), _ast_depth(node.right))
    if isinstance(node, Neg):
        return 1 + _ast_depth(node.operand)
    return 1


def _error(exc: UnexpectedInput, text: str, offset: int) -> FormulaError:
    if isinstance(exc, UnexpectedEOF) or (
        isinstance(exc, UnexpectedToken) and exc.token.type == "$END"
    ):
        end = len(text)
        return FormulaError("This formula is not finished", end, end)
    if isinstance(exc, UnexpectedCharacters):
        pos = (exc.pos_in_stream or 0) + offset
        return FormulaError(f"Unknown character '{exc.char}' at position {pos + 1}", pos)
    if isinstance(exc, UnexpectedToken):
        pos = (exc.token.start_pos or 0) + offset
        end = (exc.token.end_pos or pos + 1) + offset
        return FormulaError(f"Unexpected '{exc.token}' at position {pos + 1}", pos, end)
    return FormulaError("This formula could not be read", 0, len(text))


def parse(text: str) -> Node:
    if len(text) > MAX_LENGTH:
        raise FormulaError(
            f"This formula is too long (more than {MAX_LENGTH} characters)", 0, len(text)
        )
    stripped = text.lstrip()
    offset = len(text) - len(stripped)
    if stripped.startswith("="):
        stripped, offset = stripped[1:], offset + 1
    if not stripped.strip():
        raise FormulaError("Enter a formula", 0, len(text))
    if _paren_depth(stripped) > MAX_DEPTH:
        raise FormulaError("This formula is too long or too deeply nested", 0, len(text))
    try:
        tree = _parser().parse(stripped)
        node = _ToAst(offset).transform(tree)
        depth = _ast_depth(node)
    except UnexpectedInput as exc:
        raise _error(exc, text, offset) from None
    except RecursionError:  # very long operator chains
        raise FormulaError("This formula is too long or too deeply nested", 0, len(text)) from None
    if depth > MAX_DEPTH:
        raise FormulaError("This formula is too long or too deeply nested", 0, len(text))
    return node
