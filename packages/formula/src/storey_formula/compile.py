"""Compile a checked formula to a SQLGlot expression (FRM-4).

References are resolved by the caller (the semantic layer), so this module never
decides table names. Identifiers and literals are SQLGlot nodes, never strings.
"""

from collections.abc import Callable
from typing import cast

from sqlglot import exp

from storey_formula.ast import BinOp, Bool, Call, Neg, Node, Number, Ref, String

Resolver = Callable[[str], exp.Expression]

_ARITHMETIC: dict[str, type[exp.Binary]] = {
    "+": exp.Add,
    "-": exp.Sub,
    "*": exp.Mul,
    "/": exp.Div,
}
_COMPARISON: dict[str, type[exp.Binary]] = {
    "=": exp.EQ,
    "<>": exp.NEQ,
    "<": exp.LT,
    "<=": exp.LTE,
    ">": exp.GT,
    ">=": exp.GTE,
}
_SIMPLE: dict[str, type[exp.Func]] = {
    "ABS": exp.Abs,
    "SUM": exp.Sum,
    "AVERAGE": exp.Avg,
    "MEDIAN": exp.Median,
    "COUNT": exp.Count,
    "UPPER": exp.Upper,
    "LOWER": exp.Lower,
    "TRIM": exp.Trim,
    "LEN": exp.Length,
    "YEAR": exp.Year,
    "MONTH": exp.Month,
    "DAY": exp.Day,
}


def _wrap(e: exp.Expression) -> exp.Expression:
    """Parenthesise compound operands so inlined expressions keep their meaning."""
    if isinstance(e, exp.Binary | exp.Neg | exp.Not | exp.Case | exp.If):
        return exp.Paren(this=e)
    return e


def _safe_divide(a: exp.Expression, b: exp.Expression) -> exp.Expression:
    """Blank (NULL) when dividing by zero or blank, never inf (Excel shows #DIV/0!)."""
    zero_or_blank = exp.or_(
        exp.EQ(this=_wrap(b), expression=exp.Literal.number(0)),
        exp.Is(this=_wrap(b), expression=exp.Null()),
    )
    return exp.Case(
        ifs=[exp.If(this=zero_or_blank, true=exp.Null())],
        default=exp.Div(this=_wrap(a), expression=_wrap(b)),
    )


def _call(node: Call, args: list[exp.Expression], raw: tuple[Node, ...]) -> exp.Expression:
    name, n = node.name, len(args)
    if name in _SIMPLE:
        return cast(exp.Expression, _SIMPLE[name](this=args[0]))
    if name == "ROUND":
        return exp.Round(this=args[0], decimals=args[1] if n > 1 else None)
    if name == "DIVIDE":
        return _safe_divide(*args)
    if name in ("MIN", "MAX"):
        if n == 1:
            return (exp.Min if name == "MIN" else exp.Max)(this=args[0])
        # Excel ignores blanks; SQL LEAST/GREATEST may not. Fall back to the others.
        filled = [exp.Coalesce(this=a, expressions=[o for o in args if o is not a]) for a in args]
        cls = exp.Least if name == "MIN" else exp.Greatest
        return cls(this=filled[0], expressions=filled[1:])
    if name == "IF":
        return exp.Case(
            ifs=[exp.If(this=args[0], true=args[1])],
            default=args[2] if n == 3 else exp.Null(),
        )
    if name == "IFS":
        pairs = [exp.If(this=args[i], true=args[i + 1]) for i in range(0, n, 2)]
        return exp.Case(ifs=pairs, default=exp.Null())
    if name == "AND":
        return cast(exp.Expression, exp.and_(*[_wrap(a) for a in args]))
    if name == "OR":
        return cast(exp.Expression, exp.or_(*[_wrap(a) for a in args]))
    if name == "NOT":
        return exp.Not(this=_wrap(args[0]))
    if name == "ISBLANK":
        return exp.Is(this=_wrap(args[0]), expression=exp.Null())
    if name == "COUNTDISTINCT":
        return exp.Count(this=exp.Distinct(expressions=[args[0]]))
    if name == "CONCAT":
        # Excel treats blank as empty text.
        parts = [
            exp.Coalesce(this=exp.cast(a, "VARCHAR"), expressions=[exp.Literal.string("")])
            for a in args
        ]
        return exp.Concat(expressions=parts)
    if name == "LEFT":
        return exp.Left(this=args[0], expression=args[1])
    if name == "RIGHT":
        return exp.Right(this=args[0], expression=args[1])
    if name == "QUARTER":
        return exp.Extract(this=exp.var("QUARTER"), expression=args[0])
    if name == "DATEDIFF":
        unit = raw[2].value.upper() if n == 3 and isinstance(raw[2], String) else "DAY"
        return exp.DateDiff(this=args[1], expression=args[0], unit=exp.var(unit))
    if name == "TODAY":
        return exp.CurrentDate()
    raise ValueError(f"no compiler rule for {name}")  # the checker rejects unknown functions


def to_sql_expr(node: Node, resolve: Resolver) -> exp.Expression:
    if isinstance(node, Number):
        literal = exp.Literal.number(str(node.value))
        # Decimal columns are stored as DOUBLE; keep literals the same so results match.
        return (
            literal if node.value == node.value.to_integral_value() else exp.cast(literal, "DOUBLE")
        )
    if isinstance(node, String):
        return exp.Literal.string(node.value)
    if isinstance(node, Bool):
        return exp.Boolean(this=node.value)
    if isinstance(node, Ref):
        return _wrap(resolve(node.name))
    if isinstance(node, Neg):
        return exp.Neg(this=_wrap(to_sql_expr(node.operand, resolve)))
    if isinstance(node, BinOp):
        left = _wrap(to_sql_expr(node.left, resolve))
        right = _wrap(to_sql_expr(node.right, resolve))
        if node.op == "/":
            return _safe_divide(left, right)
        cls = _ARITHMETIC.get(node.op) or _COMPARISON[node.op]
        return cast(exp.Expression, cls(this=left, expression=right))
    args = [to_sql_expr(a, resolve) for a in node.args]
    return _call(node, args, node.args)
