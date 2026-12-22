"""Schema introspection and schema linking.

Linking scores every table/column against the question so the parser (and a
human reviewer) can see *why* a table was chosen, instead of trusting a
black-box generation step. Scoring is lexical and deterministic: exact name
hits, synonym hits, and value hits (e.g. the word "North" matches distinct
values in customers.region).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

SYNONYMS: dict[str, list[str]] = {
    "customers": ["customer", "client", "account", "buyer"],
    "products": ["product", "item", "sku"],
    "orders": ["order", "purchase", "sale", "transaction"],
    "region": ["region", "territory", "area", "zone"],
    "segment": ["segment", "tier", "customer type"],
    "category": ["category", "product type", "department"],
    "status": ["status", "state"],
    "order_date": ["date", "month", "year", "when", "time"],
    "quantity": ["quantity", "units", "volume", "qty"],
    "unit_price": ["price", "revenue", "sales", "amount", "value"],
    "country": ["country", "nation"],
    "name": ["name"],
}


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    not_null: bool
    primary_key: bool


@dataclass
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    row_count: int = 0
    foreign_keys: list[tuple[str, str, str]] = field(default_factory=list)  # col, ref_table, ref_col

    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


@dataclass
class LinkedElement:
    kind: str  # "table" | "column"
    table: str
    column: str | None
    score: float
    reasons: list[str]


def introspect(conn: sqlite3.Connection) -> dict[str, Table]:
    """Read tables, columns, FKs and row counts from sqlite_master/PRAGMAs."""
    tables: dict[str, Table] = {}
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    for (name,) in [(r[0],) for r in rows]:
        cols = [Column(r[1], r[2] or "TEXT", bool(r[3]), bool(r[5]))
                for r in conn.execute(f"PRAGMA table_info({name})")]
        fks = [(r[3], r[2], r[4]) for r in conn.execute(f"PRAGMA foreign_key_list({name})")]
        count = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        tables[name] = Table(name, cols, count, fks)
    return tables


def distinct_values(conn: sqlite3.Connection, table: str, column: str, limit: int = 50) -> list[str]:
    rows = conn.execute(
        f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL LIMIT ?", (limit,)
    ).fetchall()
    return [str(r[0]) for r in rows]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def link_schema(question: str, schema: dict[str, Table],
                conn: sqlite3.Connection | None = None) -> list[LinkedElement]:
    """Score tables/columns against the question, highest first.

    Weights: exact name 3.0, synonym 2.0, distinct-value mention 2.5
    (value mentions are strong evidence, e.g. "in the North region").
    """
    q = question.lower()
    qtok = _tokens(question)
    out: list[LinkedElement] = []
    for table in schema.values():
        tscore, treasons = 0.0, []
        if table.name in qtok or table.name.rstrip("s") in qtok:
            tscore += 3.0
            treasons.append("table name mentioned")
        for syn in SYNONYMS.get(table.name, []):
            if syn in q:
                tscore += 2.0
                treasons.append(f"synonym '{syn}'")
                break
        for col in table.columns:
            score, reasons = 0.0, []
            if col.name in qtok or col.name.replace("_", " ") in q:
                score += 3.0
                reasons.append("column name mentioned")
            for syn in SYNONYMS.get(col.name, []):
                if syn in q:
                    score += 2.0
                    reasons.append(f"synonym '{syn}'")
                    break
            if conn is not None and col.type.upper() == "TEXT" and not col.primary_key:
                for val in distinct_values(conn, table.name, col.name):
                    if len(val) > 2 and val.lower() in q:
                        score += 2.5
                        reasons.append(f"value '{val}' mentioned")
                        break
            if score:
                out.append(LinkedElement("column", table.name, col.name, score, reasons))
                tscore += score * 0.5
        if tscore:
            out.append(LinkedElement("table", table.name, None, round(tscore, 2), treasons))
    return sorted(out, key=lambda e: (-e.score, e.table, e.column or ""))


def relevant_tables(linked: list[LinkedElement], threshold: float = 1.0) -> list[str]:
    return [e.table for e in linked if e.kind == "table" and e.score >= threshold]
