"""Rule/grammar-based intent parsing: question -> structured intent -> SQL.

This is the deterministic core. An LLM generator can be injected via
``generate_sql(..., llm_fn=...)`` (env-gated by the caller); its output goes
through the same guard as rule-generated SQL. No LLM call is made here and
none is claimed: with no ``llm_fn`` the grammar below is the whole system,
which is exactly what the evaluation set measures.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field

# metric key -> (SQL expression, alias, human label)
METRICS: dict[str, tuple[str, str, str]] = {
    "revenue": ("ROUND(SUM(o.quantity * o.unit_price), 2)", "revenue", "total revenue"),
    "order_count": ("COUNT(*)", "order_count", "number of orders"),
    "customer_count": ("COUNT(DISTINCT c.id)", "customer_count", "number of customers"),
    "product_count": ("COUNT(DISTINCT p.id)", "product_count", "number of products"),
    "avg_order_value": ("ROUND(AVG(o.quantity * o.unit_price), 2)", "avg_order_value", "average order value"),
    "units": ("SUM(o.quantity)", "units_sold", "units sold"),
    "avg_quantity": ("ROUND(AVG(o.quantity), 2)", "avg_quantity", "average quantity per order"),
}
# dimension key -> (SQL expression, alias, join it requires)
DIMENSIONS: dict[str, tuple[str, str, str | None]] = {
    "region": ("c.region", "region", "customers"),
    "segment": ("c.segment", "segment", "customers"),
    "country": ("c.country", "country", "customers"),
    "customer": ("c.name", "customer", "customers"),
    "category": ("p.category", "category", "products"),
    "product": ("p.name", "product", "products"),
    "status": ("o.status", "status", None),
    "month": ("strftime('%Y-%m', o.order_date)", "month", None),
    "year": ("strftime('%Y', o.order_date)", "year", None),
}
KNOWN_VALUES = {
    "region": ["North", "South", "East", "West"],
    "category": ["Software", "Hardware", "Services"],
    "segment": ["Enterprise", "SMB", "Mid-Market"],
    "status": ["completed", "pending", "refunded"],
    "country": ["India", "UAE", "Norway", "Singapore"],
}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}


@dataclass
class Filter:
    sql: str
    param: object
    description: str
    join: str | None = None


@dataclass
class Intent:
    metric: str
    dimension: str | None = None
    filters: list[Filter] = field(default_factory=list)
    limit: int | None = None
    ascending: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class Clarification:
    questions: list[str]
    reason: str


def detect_ambiguity(q: str) -> Clarification | None:
    """Ask instead of guessing when the question under-specifies the query."""
    questions: list[str] = []
    if re.search(r"\b(best|top|worst|leading)\b", q) and not re.search(
            r"revenue|sales|orders|units|quantity|customers|value", q):
        questions.append("Best by which metric — revenue, order count, or units sold?")
    if re.search(r"\b(recent|recently|lately)\b", q) and not re.search(r"\b(19|20)\d\d\b|last \d+", q):
        questions.append("What period counts as recent — e.g. last 30 days, or a specific year?")
    if re.search(r"\b(performance|doing well|healthy)\b", q):
        questions.append("Which measure of performance — revenue, orders, or average order value?")
    if re.search(r"^(show|get|list)?\s*(it|them|those|that)\b", q.strip()):
        questions.append("What should I show? Please name a metric such as revenue or order count.")
    if re.search(r"\baverage\b", q) and not re.search(r"order|value|quantity|price|revenue", q):
        questions.append("Average of what — order value, quantity, or price?")
    if questions:
        return Clarification(questions, "question is ambiguous")
    return None


def _detect_metric(q: str) -> str | None:
    if re.search(r"average (order )?value|avg order|aov\b", q):
        return "avg_order_value"
    if re.search(r"average quantity|avg quantity", q):
        return "avg_quantity"
    if re.search(r"how many customers|number of customers|count of customers", q):
        return "customer_count"
    if re.search(r"how many products|number of products", q):
        return "product_count"
    if re.search(r"how many orders|number of orders|order count|count of orders|orders (by|per)\b", q):
        return "order_count"
    if re.search(r"units sold|quantity sold|total quantity|units (by|per)\b", q):
        return "units"
    if re.search(r"revenue|sales|total amount|earnings|income", q):
        return "revenue"
    if re.search(r"\borders\b", q):
        return "order_count"
    if re.search(r"\bcustomers\b", q):
        return "customer_count"
    return None


def _detect_dimension(q: str) -> str | None:
    m = re.search(r"\b(?:by|per|for each|across)\s+(region|segment|country|customer|category|product|status|month|year)s?\b", q)
    if m:
        return m.group(1)
    if re.search(r"monthly|over time|trend|each month", q):
        return "month"
    if re.search(r"yearly|annual|each year", q):
        return "year"
    if re.search(r"(?:top|bottom|lowest|highest) \d+ (products?|customers?)", q):
        return "product" if "product" in q else "customer"
    return None


def parse_intent(question: str) -> Intent | Clarification:
    q = question.lower().strip().rstrip("?.")
    amb = detect_ambiguity(q)
    if amb:
        return amb
    metric = _detect_metric(q)
    if metric is None:
        return Clarification(
            ["Which metric should I compute — revenue, order count, units sold, "
             "customer count, or average order value?"], "no metric recognised")
    intent = Intent(metric=metric, dimension=_detect_dimension(q))
    # Value filters: a known dimension value mentioned in the question.
    expr_for = {"region": ("c.region", "customers"), "category": ("p.category", "products"),
                "segment": ("c.segment", "customers"), "status": ("o.status", None),
                "country": ("c.country", "customers")}
    for dim, values in KNOWN_VALUES.items():
        for val in values:
            if re.search(rf"\b{re.escape(val.lower())}\b", q):
                expr, join = expr_for[dim]
                intent.filters.append(Filter(f"{expr} = ?", val, f"{dim} = {val}", join))
    # Revenue defaults to completed orders; stated, never silent.
    if metric == "revenue" and not any(f.description.startswith("status") for f in intent.filters) \
            and "all statuses" not in q:
        intent.filters.append(Filter("o.status = ?", "completed", "status = completed (default for revenue)"))
        intent.notes.append("Revenue counts completed orders only; say 'all statuses' to include pending/refunded.")
    # Time filters.
    ym = re.search(r"\b(20\d\d)\b", q)
    month_hit = next((m for m in MONTHS if re.search(rf"\b{m}\b", q)), None)
    if month_hit and ym:
        intent.filters.append(Filter("strftime('%Y-%m', o.order_date) = ?",
                                     f"{ym.group(1)}-{MONTHS[month_hit]:02d}",
                                     f"month = {month_hit.title()} {ym.group(1)}"))
    elif ym and intent.dimension != "year":
        intent.filters.append(Filter("strftime('%Y', o.order_date) = ?", ym.group(1), f"year = {ym.group(1)}"))
    m = re.search(r"(?:quantity|units)\s+(?:over|above|more than|greater than)\s+(\d+)", q)
    if m:
        intent.filters.append(Filter("o.quantity > ?", int(m.group(1)), f"quantity > {m.group(1)}"))
    m = re.search(r"\b(?:top|first|limit)\s+(\d+)\b", q)
    if m:
        intent.limit = min(int(m.group(1)), 100)
    if re.search(r"\b(bottom|lowest|least|worst)\b", q):
        intent.ascending = True
        m = re.search(r"\b(?:bottom|lowest)\s+(\d+)\b", q)
        if m:
            intent.limit = min(int(m.group(1)), 100)
    return intent


def intent_to_sql(intent: Intent) -> tuple[str, tuple]:
    expr, alias, _ = METRICS[intent.metric]
    joins: set[str] = set()
    if intent.metric == "customer_count":
        joins.add("customers")
    if intent.metric == "product_count":
        joins.add("products")
    dim_expr = dim_alias = None
    if intent.dimension:
        dim_expr, dim_alias, join = DIMENSIONS[intent.dimension]
        if join:
            joins.add(join)
    for f in intent.filters:
        if f.join:
            joins.add(f.join)
    select = f"{dim_expr} AS {dim_alias}, {expr} AS {alias}" if dim_expr else f"{expr} AS {alias}"
    sql = f"SELECT {select} FROM orders o"
    if "customers" in joins:
        sql += " JOIN customers c ON c.id = o.customer_id"
    if "products" in joins:
        sql += " JOIN products p ON p.id = o.product_id"
    params: tuple = ()
    if intent.filters:
        sql += " WHERE " + " AND ".join(f.sql for f in intent.filters)
        params = tuple(f.param for f in intent.filters)
    if dim_expr:
        sql += f" GROUP BY {dim_expr}"
        if intent.dimension in ("month", "year"):
            sql += f" ORDER BY {dim_alias} ASC"
        else:
            sql += f" ORDER BY {alias} {'ASC' if intent.ascending else 'DESC'}"
    if intent.limit:
        sql += f" LIMIT {intent.limit}"
    return sql, params


def llm_configured() -> bool:
    """True only if the operator supplied an LLM key; core never requires it."""
    return bool(os.environ.get("QUERYLINE_LLM_API_KEY"))


def generate_sql(question: str, llm_fn: Callable[[str], str] | None = None) -> tuple[str, tuple, Intent | None] | Clarification:
    """Grammar path by default; injected LLM output is returned untrusted.

    Callers MUST run the result through guard.validate_sql either way.
    """
    if llm_fn is not None:
        return llm_fn(question), (), None
    parsed = parse_intent(question)
    if isinstance(parsed, Clarification):
        return parsed
    sql, params = intent_to_sql(parsed)
    return sql, params, parsed
