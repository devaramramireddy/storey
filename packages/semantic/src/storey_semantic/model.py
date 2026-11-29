"""The semantic model: datasets, columns, calculated columns, measures, relationships (SEM-1..3)."""

from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal

from sqlglot import exp

from storey_formula.ast import Node
from storey_formula.check import Field, check
from storey_formula.compile import to_sql_expr
from storey_formula.errors import FormulaError
from storey_formula.functions import FType, same_family
from storey_formula.parser import parse

Cardinality = Literal["many_to_one", "one_to_one"]
MeasureFormat = Literal["number", "currency", "percent"]


@dataclass(frozen=True)
class Column:
    name: str
    type: FType


@dataclass(frozen=True)
class CalculatedColumn:
    name: str
    formula: str


@dataclass(frozen=True)
class Measure:
    name: str
    formula: str
    format: MeasureFormat = "number"
    decimals: int = 0
    currency: str | None = None
    description: str = ""


@dataclass
class Dataset:
    id: str
    name: str
    parquet_path: str
    columns: list[Column]
    calculated: list[CalculatedColumn] = field(default_factory=list)
    measures: list[Measure] = field(default_factory=list)

    @property
    def view(self) -> str:
        return f"ds_{self.id}"


@dataclass(frozen=True)
class Relationship:
    from_dataset: str
    from_column: str
    to_dataset: str
    to_column: str
    cardinality: Cardinality = "many_to_one"


@dataclass(frozen=True)
class ModelError:
    dataset: str
    field: str | None
    message: str


Definition = Column | CalculatedColumn | Measure


class Scope:
    """Name resolution, types and SQL expressions for one dataset's fields."""

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset
        self.defs: dict[str, Definition] = {}
        definitions: list[Definition] = [*dataset.columns, *dataset.calculated, *dataset.measures]
        for d in definitions:
            self.defs.setdefault(d.name.lower(), d)
        self._types: dict[str, FType] = {}
        self._visiting: set[str] = set()

    def definition(self, name: str) -> Definition | None:
        return self.defs.get(name.lower())

    def _enter(self, name: str) -> None:
        if name.lower() in self._visiting:
            raise FormulaError(f"[{name}] refers to itself (directly or through other fields)")
        self._visiting.add(name.lower())

    def field(self, name: str) -> Field | None:
        d = self.definition(name)
        if d is None:
            return None
        if isinstance(d, Column):
            return Field(d.name, "column", d.type)
        kind: Literal["column", "measure"] = "measure" if isinstance(d, Measure) else "column"
        key = d.name.lower()
        if key not in self._types:
            self._enter(d.name)
            try:
                self._types[key] = check(parse(d.formula), self.field).type
            finally:
                self._visiting.discard(key)
        return Field(d.name, kind, self._types[key])

    def expr(self, name: str, alias: str) -> exp.Expression:
        d = self.definition(name)
        if d is None:
            raise FormulaError(f"There is no column or measure called [{name}]")
        if isinstance(d, Column):
            return exp.column(d.name, table=alias, quoted=True)
        self._enter(d.name)
        try:
            return to_sql_expr(parse(d.formula), lambda n: self.expr(n, alias))
        finally:
            self._visiting.discard(d.name.lower())

    def compile(self, node: Node, alias: str) -> exp.Expression:
        return to_sql_expr(node, lambda n: self.expr(n, alias))


@dataclass
class SemanticModel:
    datasets: list[Dataset]
    relationships: list[Relationship] = field(default_factory=list)

    def dataset(self, ref: str) -> Dataset | None:
        for d in self.datasets:
            if d.id == ref or d.name.lower() == ref.lower():
                return d
        return None

    @cached_property
    def _scopes(self) -> dict[str, Scope]:
        return {d.id: Scope(d) for d in self.datasets}

    def scope(self, dataset: Dataset) -> Scope:
        return self._scopes[dataset.id]

    def validate(self) -> list[ModelError]:
        errors: list[ModelError] = []
        for ds in self.datasets:
            seen: set[str] = set()
            every: list[Definition] = [*ds.columns, *ds.calculated, *ds.measures]
            for d in every:
                if d.name.lower() in seen:
                    errors.append(
                        ModelError(
                            ds.name, d.name, f"The name [{d.name}] is already used in {ds.name}"
                        )
                    )
                seen.add(d.name.lower())
            scope = Scope(ds)
            formulas: list[CalculatedColumn | Measure] = [*ds.calculated, *ds.measures]
            for d in formulas:
                try:
                    checked = check(parse(d.formula), scope.field)
                except FormulaError as err:
                    errors.append(ModelError(ds.name, d.name, f"[{d.name}]: {err.message}"))
                    continue
                if isinstance(d, CalculatedColumn) and checked.kind == "measure":
                    errors.append(
                        ModelError(
                            ds.name,
                            d.name,
                            (
                                f"[{d.name}]: a calculated column can't use aggregates; "
                                "make it a measure instead"
                            ),
                        )
                    )
                if isinstance(d, Measure) and checked.kind == "column":
                    errors.append(
                        ModelError(
                            ds.name,
                            d.name,
                            (f"[{d.name}]: a measure needs an aggregate such as SUM(...)"),
                        )
                    )
        errors.extend(self._relationship_errors())
        return errors

    def _relationship_errors(self) -> list[ModelError]:
        errors = []
        for rel in self.relationships:
            left, right = self.dataset(rel.from_dataset), self.dataset(rel.to_dataset)
            if left is None or right is None:
                errors.append(
                    ModelError(rel.from_dataset, None, "A relationship points to a missing dataset")
                )
                continue
            lf, rf = Scope(left).field(rel.from_column), Scope(right).field(rel.to_column)
            if lf is None or rf is None or lf.kind == "measure" or rf.kind == "measure":
                errors.append(
                    ModelError(
                        left.name,
                        rel.from_column,
                        "A relationship must join two columns that exist",
                    )
                )
            elif not same_family(lf.type, rf.type):
                errors.append(
                    ModelError(
                        left.name,
                        rel.from_column,
                        (
                            f"[{lf.name}] and [{rf.name}] have different types, "
                            "so they can't be joined"
                        ),
                    )
                )
        return errors
