"""Formula syntax tree. Every node carries its character span in the original text."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Number:
    value: Decimal
    start: int
    end: int


@dataclass(frozen=True)
class String:
    value: str
    start: int
    end: int


@dataclass(frozen=True)
class Bool:
    value: bool
    start: int
    end: int


@dataclass(frozen=True)
class Ref:
    name: str
    start: int
    end: int


@dataclass(frozen=True)
class Call:
    name: str  # upper-case
    args: tuple["Node", ...]
    start: int
    end: int


@dataclass(frozen=True)
class BinOp:
    op: str
    left: "Node"
    right: "Node"
    start: int
    end: int


@dataclass(frozen=True)
class Neg:
    operand: "Node"
    start: int
    end: int


Node = Number | String | Bool | Ref | Call | BinOp | Neg
