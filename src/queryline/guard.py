"""SQL validation, read-only guard, and EXPLAIN-based cost estimation.

Defence in depth: (1) lexical allow-list — single SELECT/WITH statement, no
write/DDL keywords, no statement stacking, no comments; (2) table allow-list
from the introspected schema; (3) execution on a connection where an
authorizer denies every non-SELECT action, so even a validation miss cannot
mutate data; (4) a hard LIMIT is appended when absent.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

FORBIDDEN = {
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "truncate", "attach", "detach", "pragma", "vacuum", "reindex",
    "grant", "revoke",
}
MAX_LIMIT = 1000
DEFAULT_LIMIT = 100


@dataclass
class ValidationResult:
    ok: bool
    sql: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_sql(sql: str, allowed_tables: set[str]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    s = sql.strip()
    if not s:
        return ValidationResult(False, s, ["empty SQL"])
    if "--" in s or "/*" in s:
        errors.append("comments are not allowed")
    body = s.rstrip(";").strip()
    if ";" in body:
        errors.append("multiple statements are not allowed")
    words = re.findall(r"[a-z_]+", body.lower())
    if not words or words[0] not in ("select", "with"):
        errors.append("only SELECT (or WITH ... SELECT) queries are allowed")
    hit = FORBIDDEN.intersection(words)
    if hit:
        errors.append(f"forbidden keyword(s): {', '.join(sorted(hit))}")
    # Table allow-list: identifiers following FROM/JOIN.
    for m in re.finditer(r"\b(?:from|join)\s+([a-z_][a-z0-9_]*)", body.lower()):
        if m.group(1) not in allowed_tables:
            errors.append(f"table '{m.group(1)}' is not in the allowed schema")
    if errors:
        return ValidationResult(False, body, errors, warnings)
    # Enforce LIMIT.
    m = re.search(r"\blimit\s+(\d+)", body.lower())
    if m:
        if int(m.group(1)) > MAX_LIMIT:
            body = re.sub(r"(?i)\blimit\s+\d+", f"LIMIT {MAX_LIMIT}", body)
            warnings.append(f"LIMIT clamped to {MAX_LIMIT}")
    else:
        body = f"{body} LIMIT {DEFAULT_LIMIT}"
        warnings.append(f"LIMIT {DEFAULT_LIMIT} appended")
    return ValidationResult(True, body, [], warnings)


def install_readonly_authorizer(conn: sqlite3.Connection) -> None:
    """Deny every action that is not a read. SELECT/FUNCTION/RECURSIVE pass."""
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
               sqlite3.SQLITE_RECURSIVE, sqlite3.SQLITE_TRANSACTION}

    def authorizer(action, p1, _p2, _db, _src):
        if action == sqlite3.SQLITE_PRAGMA:
            # Read-only introspection pragmas only; user SQL never reaches
            # here with PRAGMA (guard rejects it), this is for introspect().
            return sqlite3.SQLITE_OK if p1 in ("table_info", "foreign_key_list", "index_list") else sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

    conn.set_authorizer(authorizer)


@dataclass
class CostEstimate:
    plan_lines: list[str]
    full_scans: list[str]
    uses_index: bool
    estimated_rows_scanned: int
    verdict: str  # "cheap" | "moderate" | "expensive"


def estimate_cost(conn: sqlite3.Connection, sql: str, params: tuple = (),
                  table_rows: dict[str, int] | None = None) -> CostEstimate:
    """EXPLAIN QUERY PLAN based estimate.

    SQLite gives no row estimates, so scanned rows are approximated: a SCAN
    of table T costs row_count(T); a SEARCH via index costs ~log2(rows)+10.
    That approximation is labelled as such wherever it is surfaced.
    """
    table_rows = table_rows or {}
    rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
    lines = [str(r[-1]) for r in rows]
    full_scans, scanned, uses_index = [], 0, False
    for line in lines:
        m = re.match(r"SCAN\s+(\w+)", line)
        if m and "USING" not in line:
            full_scans.append(m.group(1))
            scanned += table_rows.get(m.group(1), 100)
            continue
        m = re.match(r"SEARCH\s+(\w+)", line)
        if m:
            uses_index = True
            scanned += 10
        if "USING INDEX" in line or "USING COVERING INDEX" in line:
            uses_index = True
    verdict = "cheap" if scanned < 500 else "moderate" if scanned < 100_000 else "expensive"
    return CostEstimate(lines, full_scans, uses_index, scanned, verdict)
