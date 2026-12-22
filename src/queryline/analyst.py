"""Orchestration: question -> linking -> intent -> guarded SQL -> rows ->
explanation + chart spec. Every stage's output is returned, so a UI or an
auditor can inspect the whole chain rather than only the final number."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from .guard import CostEstimate, estimate_cost, install_readonly_authorizer, validate_sql
from .parser import METRICS, Clarification, Intent, generate_sql
from .schema import LinkedElement, Table, introspect, link_schema


@dataclass
class ChartSpec:
    kind: str  # "bar" | "line" | "table" | "kpi"
    x: str | None
    y: str | None
    reason: str


@dataclass
class Answer:
    question: str
    clarification: list[str] | None = None
    sql: str | None = None
    params: tuple = ()
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    explanation: str = ""
    chart: ChartSpec | None = None
    linked: list[LinkedElement] = field(default_factory=list)
    cost: CostEstimate | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def choose_chart(columns: list[str], rows: list[tuple], dimension: str | None) -> ChartSpec:
    """Chart selection by result shape, not by guessing intent."""
    if len(rows) == 1 and len(columns) == 1:
        return ChartSpec("kpi", None, columns[0], "single scalar result")
    if len(columns) != 2 or not rows:
        return ChartSpec("table", None, None, "result is not a single category/metric pair")
    if dimension in ("month", "year"):
        return ChartSpec("line", columns[0], columns[1], "time dimension on x-axis")
    if len(rows) > 30:
        return ChartSpec("table", columns[0], columns[1], "more than 30 categories; bars would be unreadable")
    if all(isinstance(r[1], (int, float)) for r in rows):
        return ChartSpec("bar", columns[0], columns[1], "categorical dimension with numeric metric")
    return ChartSpec("table", columns[0], columns[1], "metric column is not numeric")


def explain(intent: Intent | None, rows: list[tuple], columns: list[str]) -> str:
    if intent is None:
        return f"Executed the supplied SQL and returned {len(rows)} row(s)."
    label = METRICS[intent.metric][2]
    parts = [f"Computed {label}"]
    if intent.dimension:
        parts.append(f"grouped by {intent.dimension}")
    if intent.filters:
        parts.append("filtered to " + ", ".join(f.description for f in intent.filters))
    if intent.limit:
        parts.append(f"limited to {intent.limit} row(s), {'lowest' if intent.ascending else 'highest'} first")
    text = " ".join(parts) + f". Returned {len(rows)} row(s)"
    if rows and len(columns) == 2:
        text += f"; top row is {rows[0][0]} = {rows[0][1]}"
    text += "."
    if intent.notes:
        text += " " + " ".join(intent.notes)
    return text


class Analyst:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.schema: dict[str, Table] = introspect(conn)
        install_readonly_authorizer(conn)

    def ask(self, question: str, llm_fn=None) -> Answer:
        linked = link_schema(question, self.schema, self.conn)
        generated = generate_sql(question, llm_fn=llm_fn)
        if isinstance(generated, Clarification):
            return Answer(question, clarification=generated.questions, linked=linked,
                          explanation="Clarification needed before querying: " + generated.reason + ".")
        sql, params, intent = generated
        verdict = validate_sql(sql, set(self.schema))
        if not verdict.ok:
            return Answer(question, sql=sql, params=params, linked=linked,
                          error="SQL rejected by guard: " + "; ".join(verdict.errors))
        table_rows = {t.name: t.row_count for t in self.schema.values()}
        # Aliases o/c/p in plan output map back for scan accounting.
        alias_rows = {**table_rows, "o": table_rows.get("orders", 0),
                      "c": table_rows.get("customers", 0), "p": table_rows.get("products", 0)}
        cost = estimate_cost(self.conn, verdict.sql, params, alias_rows)
        cur = self.conn.execute(verdict.sql, params)
        columns = [d[0] for d in cur.description]
        rows = [tuple(r) for r in cur.fetchall()]
        dimension = intent.dimension if intent else None
        return Answer(question, sql=verdict.sql, params=params, columns=columns, rows=rows,
                      explanation=explain(intent, rows, columns),
                      chart=choose_chart(columns, rows, dimension), linked=linked,
                      cost=cost, warnings=verdict.warnings)

    def run_sql(self, sql: str, params: tuple = ()) -> Answer:
        """Guarded raw-SQL path (used by tests and the guard demo)."""
        verdict = validate_sql(sql, set(self.schema))
        if not verdict.ok:
            return Answer(sql, sql=sql, error="SQL rejected by guard: " + "; ".join(verdict.errors))
        cur = self.conn.execute(verdict.sql, params)
        columns = [d[0] for d in cur.description]
        rows = [tuple(r) for r in cur.fetchall()]
        return Answer(sql, sql=verdict.sql, columns=columns, rows=rows,
                      chart=choose_chart(columns, rows, None), warnings=verdict.warnings)
