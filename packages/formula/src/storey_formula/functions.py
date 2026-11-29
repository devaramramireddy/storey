"""The functions formulas may use (FRM-3), with their argument and result types."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from storey_formula.ast import Node, String
from storey_formula.errors import FormulaError

FType = Literal["number", "string", "boolean", "date", "datetime"]
DATE_UNITS = ("day", "month", "year")
TYPE_WORDS: dict[str, str] = {
    "number": "a number",
    "string": "text",
    "boolean": "TRUE/FALSE",
    "date": "a date",
    "datetime": "a date and time",
}


def is_date(t: FType) -> bool:
    return t in ("date", "datetime")


def same_family(a: FType, b: FType) -> bool:
    return a == b or (is_date(a) and is_date(b))


Checker = Callable[["Call_", Sequence[FType]], FType]


@dataclass(frozen=True)
class Call_:
    """What a type rule needs to know about the call being checked."""

    name: str
    args: tuple[Node, ...]
    start: int
    end: int


@dataclass(frozen=True)
class Fn:
    name: str
    min_args: int
    max_args: int | None
    aggregate: Callable[[int], bool]
    check: Checker
    description: str


def _fail(call: Call_, message: str) -> FormulaError:
    return FormulaError(message, call.start, call.end)


def _need(call: Call_, types: Sequence[FType], index: int, want: FType | str) -> None:
    got = types[index]
    ok = is_date(got) if want == "date" else got == want
    if not ok:
        raise _fail(
            call, f"{call.name} needs {TYPE_WORDS.get(str(want), want)} here, not {TYPE_WORDS[got]}"
        )


def _numbers(call: Call_, types: Sequence[FType]) -> FType:
    for i in range(len(types)):
        _need(call, types, i, "number")
    return "number"


def _strings_then_number(call: Call_, types: Sequence[FType]) -> FType:
    _need(call, types, 0, "string")
    if len(types) > 1:
        _need(call, types, 1, "number")
    return "string"


def _string(call: Call_, types: Sequence[FType]) -> FType:
    _need(call, types, 0, "string")
    return "string"


def _len(call: Call_, types: Sequence[FType]) -> FType:
    _need(call, types, 0, "string")
    return "number"


def _date_part(call: Call_, types: Sequence[FType]) -> FType:
    _need(call, types, 0, "date")
    return "number"


def _booleans(call: Call_, types: Sequence[FType]) -> FType:
    for i in range(len(types)):
        _need(call, types, i, "boolean")
    return "boolean"


def _any_boolean(call: Call_, types: Sequence[FType]) -> FType:
    return "boolean"


def _count(call: Call_, types: Sequence[FType]) -> FType:
    return "number"


def _concat(call: Call_, types: Sequence[FType]) -> FType:
    return "string"


def _min_max(call: Call_, types: Sequence[FType]) -> FType:
    first = types[0]
    if len(types) == 1:
        if first == "boolean":
            raise _fail(call, f"{call.name} can't be used on TRUE/FALSE values")
        return first
    for t in types[1:]:
        if not same_family(first, t):
            raise _fail(call, f"All values in {call.name} must be the same kind")
    if first not in ("number", "date", "datetime"):
        raise _fail(call, f"{call.name} of several values needs numbers or dates")
    return first


def _if(call: Call_, types: Sequence[FType]) -> FType:
    if types[0] != "boolean":
        raise _fail(call, "The condition in IF must be TRUE or FALSE (for example [Price] > 0)")
    if len(types) == 3 and not same_family(types[1], types[2]):
        raise _fail(call, "Both results of IF must be the same kind (number, text, date...)")
    return types[1]


def _ifs(call: Call_, types: Sequence[FType]) -> FType:
    if len(types) % 2:
        raise _fail(call, 'IFS needs condition and result pairs, like IFS([a] > 1, "big", ...)')
    conditions, results = types[0::2], types[1::2]
    if any(c != "boolean" for c in conditions):
        raise _fail(call, "Each condition in IFS must be TRUE or FALSE")
    if any(not same_family(results[0], r) for r in results):
        raise _fail(call, "All results of IFS must be the same kind (number, text, date...)")
    return results[0]


def _datediff(call: Call_, types: Sequence[FType]) -> FType:
    _need(call, types, 0, "date")
    _need(call, types, 1, "date")
    if len(types) == 3:
        unit = call.args[2]
        if not isinstance(unit, String):
            raise _fail(call, 'The unit in DATEDIFF must be text in quotes, like "day"')
        if unit.value.lower() not in DATE_UNITS:
            raise _fail(call, 'The unit must be "day", "month" or "year"')
    return "number"


def _today(call: Call_, types: Sequence[FType]) -> FType:
    return "date"


def _agg_number(call: Call_, types: Sequence[FType]) -> FType:
    _need(call, types, 0, "number")
    return "number"


ALWAYS: Callable[[int], bool] = lambda n: True  # noqa: E731
NEVER: Callable[[int], bool] = lambda n: False  # noqa: E731
ONE_ARG: Callable[[int], bool] = lambda n: n == 1  # noqa: E731

FUNCTIONS: dict[str, Fn] = {
    f.name: f
    for f in [
        Fn("ROUND", 1, 2, NEVER, _numbers, "Round a number: ROUND([Price], 2)"),
        Fn("ABS", 1, 1, NEVER, _numbers, "Absolute value"),
        Fn("DIVIDE", 2, 2, NEVER, _numbers, "Safe divide; blank when dividing by zero"),
        Fn("MIN", 1, None, ONE_ARG, _min_max, "Smallest value (of a column, or of several values)"),
        Fn("MAX", 1, None, ONE_ARG, _min_max, "Largest value (of a column, or of several values)"),
        Fn("IF", 2, 3, NEVER, _if, "IF(condition, value if true, value if false)"),
        Fn("IFS", 2, None, NEVER, _ifs, "First result whose condition is TRUE"),
        Fn("AND", 1, None, NEVER, _booleans, "TRUE if all conditions are TRUE"),
        Fn("OR", 1, None, NEVER, _booleans, "TRUE if any condition is TRUE"),
        Fn("NOT", 1, 1, NEVER, _booleans, "Opposite of a condition"),
        Fn("ISBLANK", 1, 1, NEVER, _any_boolean, "TRUE if the value is blank"),
        Fn("SUM", 1, 1, ALWAYS, _agg_number, "Total of a column"),
        Fn("AVERAGE", 1, 1, ALWAYS, _agg_number, "Average of a column"),
        Fn("MEDIAN", 1, 1, ALWAYS, _agg_number, "Middle value of a column"),
        Fn("COUNT", 1, 1, ALWAYS, _count, "Number of non-blank values"),
        Fn("COUNTDISTINCT", 1, 1, ALWAYS, _count, "Number of different values"),
        Fn("CONCAT", 1, None, NEVER, _concat, "Join text together"),
        Fn("LEFT", 2, 2, NEVER, _strings_then_number, "First characters: LEFT([City], 3)"),
        Fn("RIGHT", 2, 2, NEVER, _strings_then_number, "Last characters: RIGHT([Code], 2)"),
        Fn("UPPER", 1, 1, NEVER, _string, "Capital letters"),
        Fn("LOWER", 1, 1, NEVER, _string, "Small letters"),
        Fn("TRIM", 1, 1, NEVER, _string, "Remove spaces at the start and end"),
        Fn("LEN", 1, 1, NEVER, _len, "Number of characters"),
        Fn("YEAR", 1, 1, NEVER, _date_part, "Year of a date"),
        Fn("QUARTER", 1, 1, NEVER, _date_part, "Quarter (1 to 4) of a date"),
        Fn("MONTH", 1, 1, NEVER, _date_part, "Month (1 to 12) of a date"),
        Fn("DAY", 1, 1, NEVER, _date_part, "Day of the month"),
        Fn("DATEDIFF", 2, 3, NEVER, _datediff, 'Time between dates: DATEDIFF(start, end, "day")'),
        Fn("TODAY", 0, 0, NEVER, _today, "Today's date"),
    ]
}
