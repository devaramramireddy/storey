"""Compile semantic queries to DuckDB SQL through SQLGlot (SEM-3, SEM-4).

This module is the only place SQL is produced (ADR 0002).
"""

from collections import deque
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import cast

from sqlglot import exp

from storey_formula.check import Checked, check
from storey_formula.errors import FormulaError
from storey_formula.functions import is_date
from storey_formula.parser import parse
from storey_semantic.model import Dataset, Relationship, Scope, SemanticModel
from storey_semantic.query import Filter, SemanticQuery, Value

DIALECT = "duckdb"


class QueryError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class CompiledQuery:
    sql: str
    columns: list[str]


def _dataset(model: SemanticModel, ref: str) -> Dataset:
    ds = model.dataset(ref)
    if ds is None:
        raise QueryError(f"There is no dataset called {ref}")
    return ds


class _Joins:
    """Joins along many-to-one / one-to-one edges only, so measures never fan out (SEM-3)."""

    def __init__(self, model: SemanticModel, base: Dataset) -> None:
        self.model = model
        self.base = base
        self.aliases: dict[str, str] = {base.id: "t0"}
        self.joins: list[tuple[Dataset, str, exp.Expression]] = []

    def _describe(self, rel: Relationship) -> str:
        left, right = self.model.dataset(rel.from_dataset), self.model.dataset(rel.to_dataset)
        left_name = left.name if left else "?"
        right_name = right.name if right else "?"
        return f"{left_name}.{rel.from_column} → {right_name}.{rel.to_column}"

    def alias_for(self, target: Dataset) -> str:
        if target.id in self.aliases:
            return self.aliases[target.id]
        safe: dict[str, tuple[str, Relationship, bool]] = {}  # dataset -> (prev, rel, forward)
        queue = deque([self.base.id])
        fan_out: Relationship | None = None
        broken: Relationship | None = None
        while queue:
            current = queue.popleft()
            for rel in self.model.relationships:
                if rel.error:
                    if target.id in (rel.from_dataset, rel.to_dataset):
                        broken = rel
                    continue
                steps = []
                if rel.from_dataset == current:
                    steps.append((rel.to_dataset, True))
                if rel.to_dataset == current:
                    steps.append((rel.from_dataset, False))
                for nxt, forward in steps:
                    if nxt == self.base.id or nxt in safe:
                        continue
                    if not forward and rel.cardinality == "many_to_one":
                        if nxt == target.id:
                            fan_out = rel
                        continue
                    safe[nxt] = (current, rel, forward)
                    queue.append(nxt)
        if target.id not in safe:
            if broken is not None and broken.error:
                raise QueryError(f"{self._describe(broken)} can't be used: {broken.error}")
            if fan_out is not None:
                raise QueryError(
                    f"{target.name} is on the 'many' side of {self._describe(fan_out)}; grouping "
                    f"by it would double-count {self.base.name} measures"
                )
            raise QueryError(
                f"{target.name} is not connected to {self.base.name}. Add a relationship first."
            )
        path = []
        node = target.id
        while node != self.base.id:
            prev, rel, forward = safe[node]
            path.append((prev, node, rel, forward))
            node = prev
        for prev, node, rel, forward in reversed(path):
            if node in self.aliases:
                continue
            alias = f"t{len(self.aliases)}"
            self.aliases[node] = alias
            ds = self.model.dataset(node)
            if ds is None:
                raise QueryError("A relationship points to a missing dataset")
            left_col, right_col = (
                (rel.from_column, rel.to_column) if forward else (rel.to_column, rel.from_column)
            )
            cond = exp.EQ(
                this=exp.column(left_col, table=self.aliases[prev], quoted=True),
                expression=exp.column(right_col, table=alias, quoted=True),
            )
            self.joins.append((ds, alias, cond))
        return self.aliases[target.id]


def resolve_field(model: SemanticModel, base: Dataset, ref: str) -> tuple[Dataset, str]:
    """ "Dataset.field" refers to another dataset, unless the base has a field with
    exactly that name (review I8), which always wins."""
    if model.scope(base).definition(ref) is not None:
        return base, ref
    best: Dataset | None = None
    for ds in model.datasets:
        longer = best is None or len(ds.name) > len(best.name)
        if ref.lower().startswith(ds.name.lower() + ".") and longer:
            best = ds
    if best is not None and model.scope(best).definition(ref[len(best.name) + 1 :]):
        return best, ref[len(best.name) + 1 :]
    return base, ref


def _literal(value: Value, ftype: str) -> exp.Expression:
    if ftype == "number":
        if isinstance(value, bool):
            raise QueryError(f"{value!r} is not a number")
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            raise QueryError(f"{value!r} is not a number") from None
        if not number.is_finite():
            raise QueryError(f"{value!r} is not a number")
        return exp.Literal.number(format(number, "f"))
    if ftype == "boolean":
        if isinstance(value, bool):
            return exp.Boolean(this=value)
        text = str(value).strip().lower()
        if text not in ("true", "false"):
            raise QueryError(f"{value!r} is not TRUE or FALSE")
        return exp.Boolean(this=text == "true")
    if ftype in ("date", "datetime"):
        return exp.cast(exp.Literal.string(str(value)), "DATE" if ftype == "date" else "TIMESTAMP")
    return exp.Literal.string(str(value))


_COMPARE: dict[str, type[exp.Binary]] = {
    "eq": exp.EQ,
    "neq": exp.NEQ,
    "gt": exp.GT,
    "gte": exp.GTE,
    "lt": exp.LT,
    "lte": exp.LTE,
}


def _condition(target: exp.Expression, flt: Filter, ftype: str) -> exp.Expression:
    if not isinstance(target, exp.Column | exp.Paren | exp.Func):
        target = exp.Paren(this=target)  # keep calculated expressions intact
    values, op = flt.values, flt.op
    if op in ("is_null", "not_null"):
        cond: exp.Expression = exp.Is(this=target, expression=exp.Null())
        return exp.Not(this=cond) if op == "not_null" else cond
    if op == "between":
        if len(values) != 2:
            raise QueryError(f"The between filter on [{flt.field}] needs two values")
        return exp.Between(
            this=target, low=_literal(values[0], ftype), high=_literal(values[1], ftype)
        )
    if op in ("in", "not_in"):
        if not values:
            raise QueryError(f"The {op} filter on [{flt.field}] needs at least one value")
        cond = exp.In(this=target, expressions=[_literal(v, ftype) for v in values])
        return exp.Not(this=cond) if op == "not_in" else cond
    if len(values) != 1:
        raise QueryError(f"The {op} filter on [{flt.field}] needs one value")
    if op == "contains":
        found = exp.StrPosition(
            this=exp.Lower(this=exp.cast(target, "VARCHAR")),
            substr=exp.Literal.string(str(values[0]).lower()),
        )
        return exp.GT(this=found, expression=exp.Literal.number(0))
    return cast(exp.Expression, _COMPARE[op](this=target, expression=_literal(values[0], ftype)))


ROW_COUNT = "__storey_rows"  # reserved, added only by our code (publishing)


def compile_query(
    model: SemanticModel, query: SemanticQuery, include_row_count: bool = False
) -> CompiledQuery:
    base = _dataset(model, query.dataset)
    base_scope = model.scope(base)
    joins = _Joins(model, base)
    selects: list[tuple[str, exp.Expression]] = []
    where: list[exp.Expression] = []
    having: list[exp.Expression] = []

    def resolve(ref: str) -> tuple[Scope, exp.Expression, str, str]:
        ds, name = resolve_field(model, base, ref)
        scope = model.scope(ds)
        try:
            found = scope.field(name)
        except FormulaError as err:
            raise QueryError(err.message) from None
        if found is None:
            raise QueryError(f"There is no field called [{ref}] in {ds.name}")
        if found.kind == "measure" and ds.id != base.id:
            raise QueryError(f"[{ref}] is a measure of {ds.name}; query that dataset instead")
        alias = joins.alias_for(ds)
        return scope, scope.expr(found.name, alias), found.kind, found.type

    try:
        for dim in query.dimensions:
            _, expr, kind, ftype = resolve(dim.field)
            if kind == "measure":
                raise QueryError(f"[{dim.field}] is a measure; it can't be used to group")
            label = dim.field
            if dim.grain:
                if not is_date(ftype):  # type: ignore[arg-type]
                    raise QueryError(
                        f"[{dim.field}] is not a date, so it can't be grouped by {dim.grain}"
                    )
                expr = exp.cast(exp.func("DATE_TRUNC", exp.Literal.string(dim.grain), expr), "DATE")
                label = f"{dim.field} ({dim.grain})"
            selects.append((label, expr))
        for name in query.measures:
            found = base_scope.field(name)
            if found is None:
                raise QueryError(f"There is no measure called [{name}] in {base.name}")
            if found.kind != "measure":
                raise QueryError(f"[{name}] is not a measure")
            selects.append((found.name, base_scope.expr(found.name, "t0")))
        for flt in query.filters:
            _, expr, kind, ftype = resolve(flt.field)
            (having if kind == "measure" else where).append(_condition(expr, flt, ftype))
    except FormulaError as err:
        raise QueryError(err.message) from None

    if not selects:
        raise QueryError("Choose at least one measure or dimension")
    if include_row_count:
        selects.append((ROW_COUNT, exp.Count(this=exp.Star())))
    labels = [label for label, _ in selects]
    select = exp.select(*[e.as_(label, quoted=True) for label, e in selects]).from_(
        exp.Table(
            this=exp.to_identifier(base.view, quoted=True),
            alias=exp.TableAlias(this=exp.to_identifier("t0")),
        )
    )
    for ds, alias, cond in joins.joins:
        select = select.join(
            exp.Table(
                this=exp.to_identifier(ds.view, quoted=True),
                alias=exp.TableAlias(this=exp.to_identifier(alias)),
            ),
            on=cond,
            join_type="left",
        )
    if where:
        select = select.where(exp.and_(*where))
    if query.dimensions:
        select = select.group_by(*[exp.Literal.number(i + 1) for i in range(len(query.dimensions))])
    if having:
        select = select.having(exp.and_(*having))
    order = []
    for key, direction in query.sort:
        if key not in labels:
            raise QueryError(f"Can't sort by [{key}]; sort by a selected dimension or measure")
        order.append(
            exp.Ordered(this=exp.Literal.number(labels.index(key) + 1), desc=direction == "desc")
        )
    if order and query.dimensions:
        # Tie-breakers: every dimension, so equal values come back in a stable order.
        used = {o.this.this for o in order}
        for i in range(len(query.dimensions)):
            if str(i + 1) not in used:
                order.append(exp.Ordered(this=exp.Literal.number(i + 1)))
    if order:
        select = select.order_by(*order)
    select = select.limit(query.limit)
    return CompiledQuery(select.sql(dialect=DIALECT), labels)


def check_formula(model: SemanticModel, dataset: str, formula: str) -> Checked:
    """Type-check a formula against a dataset (FRM-5). Raises FormulaError."""
    return check(parse(formula), model.scope(_dataset(model, dataset)).field)


def _view(ds: Dataset) -> exp.Table:
    return exp.Table(
        this=exp.to_identifier(ds.view, quoted=True),
        alias=exp.TableAlias(this=exp.to_identifier("t0")),
    )


def preview_rows(
    model: SemanticModel, dataset: str, formula: str, limit: int = 10
) -> CompiledQuery:
    ds = _dataset(model, dataset)
    scope = model.scope(ds)
    node = parse(formula)
    checked = check(node, scope.field)
    if checked.kind != "column":
        raise QueryError("This formula is a measure; preview it as a single value")
    refs = sorted(checked.columns)
    selects = [(r, scope.expr(r, "t0")) for r in refs] + [("Result", scope.compile(node, "t0"))]
    select = exp.select(*[e.as_(n, quoted=True) for n, e in selects]).from_(_view(ds)).limit(limit)
    return CompiledQuery(select.sql(dialect=DIALECT), [n for n, _ in selects])


def preview_value(model: SemanticModel, dataset: str, formula: str) -> CompiledQuery:
    ds = _dataset(model, dataset)
    scope = model.scope(ds)
    node = parse(formula)
    if check(node, scope.field).kind != "measure":
        raise QueryError("This formula is a calculated column; preview it as rows")
    select = exp.select(scope.compile(node, "t0").as_("Result", quoted=True)).from_(_view(ds))
    return CompiledQuery(select.sql(dialect=DIALECT), ["Result"])


def uniqueness_query(model: SemanticModel, dataset: str, column: str) -> CompiledQuery:
    """How many rows repeat a value of `column` (0 means it is a valid 'one' side)."""
    ds = _dataset(model, dataset)
    col = model.scope(ds).expr(column, "t0")
    duplicates = exp.Sub(
        this=exp.Count(this=col),
        expression=exp.Count(this=exp.Distinct(expressions=[col])),
    )
    select = exp.select(duplicates.as_("duplicates", quoted=True)).from_(_view(ds))
    return CompiledQuery(select.sql(dialect=DIALECT), ["duplicates"])


def field_range_query(model: SemanticModel, dataset: str, field: str) -> CompiledQuery:
    """Smallest and largest value of a row-level field (date filter bounds)."""
    ds = _dataset(model, dataset)
    scope = model.scope(ds)
    found = scope.field(field)
    if found is None or found.kind == "measure":
        raise QueryError(f"There is no column called [{field}] in {ds.name}")
    col = scope.expr(found.name, "t0")
    select = exp.select(
        exp.Min(this=col).as_("min", quoted=True), exp.Max(this=col).as_("max", quoted=True)
    ).from_(_view(ds))
    return CompiledQuery(select.sql(dialect=DIALECT), ["min", "max"])
