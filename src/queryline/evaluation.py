"""Execution-accuracy evaluation: generated SQL is correct iff its result
set equals the gold SQL's result set (order-sensitive only where the
question implies ranking). This is the standard text-to-SQL metric and is
stricter than string match in the ways that matter, looser where SQL has
equivalent spellings."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .analyst import Analyst


@dataclass(frozen=True)
class EvalCase:
    question: str
    gold_sql: str
    gold_params: tuple = ()
    ordered: bool = False


EVAL_SET: list[EvalCase] = [
    EvalCase("What is the total revenue?",
             "SELECT ROUND(SUM(quantity*unit_price),2) FROM orders WHERE status='completed'"),
    EvalCase("Revenue by region",
             "SELECT c.region, ROUND(SUM(o.quantity*o.unit_price),2) FROM orders o "
             "JOIN customers c ON c.id=o.customer_id WHERE o.status='completed' GROUP BY c.region"),
    EvalCase("Revenue by category",
             "SELECT p.category, ROUND(SUM(o.quantity*o.unit_price),2) FROM orders o "
             "JOIN products p ON p.id=o.product_id WHERE o.status='completed' GROUP BY p.category"),
    EvalCase("How many orders by status?",
             "SELECT status, COUNT(*) FROM orders GROUP BY status"),
    EvalCase("Top 3 products by revenue",
             "SELECT p.name, ROUND(SUM(o.quantity*o.unit_price),2) AS r FROM orders o "
             "JOIN products p ON p.id=o.product_id WHERE o.status='completed' "
             "GROUP BY p.name ORDER BY r DESC LIMIT 3", ordered=True),
    EvalCase("Monthly revenue trend",
             "SELECT strftime('%Y-%m',order_date), ROUND(SUM(quantity*unit_price),2) "
             "FROM orders WHERE status='completed' GROUP BY 1 ORDER BY 1", ordered=True),
    EvalCase("Revenue in the North region",
             "SELECT ROUND(SUM(o.quantity*o.unit_price),2) FROM orders o "
             "JOIN customers c ON c.id=o.customer_id WHERE c.region='North' AND o.status='completed'"),
    EvalCase("Average order value by segment",
             "SELECT c.segment, ROUND(AVG(o.quantity*o.unit_price),2) FROM orders o "
             "JOIN customers c ON c.id=o.customer_id GROUP BY c.segment"),
    EvalCase("How many orders in 2024?",
             "SELECT COUNT(*) FROM orders WHERE strftime('%Y',order_date)='2024'"),
    EvalCase("Units sold by category",
             "SELECT p.category, SUM(o.quantity) FROM orders o "
             "JOIN products p ON p.id=o.product_id GROUP BY p.category"),
    EvalCase("Revenue by year",
             "SELECT strftime('%Y',order_date), ROUND(SUM(quantity*unit_price),2) "
             "FROM orders WHERE status='completed' GROUP BY 1 ORDER BY 1", ordered=True),
    EvalCase("How many customers by region?",
             "SELECT c.region, COUNT(DISTINCT c.id) FROM orders o "
             "JOIN customers c ON c.id=o.customer_id GROUP BY c.region"),
    EvalCase("Revenue for Software in 2024",
             "SELECT ROUND(SUM(o.quantity*o.unit_price),2) FROM orders o "
             "JOIN products p ON p.id=o.product_id WHERE p.category='Software' "
             "AND o.status='completed' AND strftime('%Y',o.order_date)='2024'"),
    EvalCase("Bottom 2 customers by revenue",
             "SELECT c.name, ROUND(SUM(o.quantity*o.unit_price),2) AS r FROM orders o "
             "JOIN customers c ON c.id=o.customer_id WHERE o.status='completed' "
             "GROUP BY c.name ORDER BY r ASC LIMIT 2", ordered=True),
]


@dataclass
class EvalReport:
    total: int
    correct: int
    failures: list[str]

    @property
    def execution_accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def _norm(rows: list[tuple], ordered: bool):
    normed = [tuple(round(v, 2) if isinstance(v, float) else v for v in r) for r in rows]
    return normed if ordered else sorted(normed, key=repr)


def run_evaluation(conn: sqlite3.Connection, cases: list[EvalCase] = EVAL_SET) -> EvalReport:
    analyst = Analyst(conn)
    failures: list[str] = []
    correct = 0
    for case in cases:
        gold = [tuple(r) for r in conn.execute(case.gold_sql, case.gold_params).fetchall()]
        answer = analyst.ask(case.question)
        if answer.error or answer.clarification:
            failures.append(f"{case.question!r}: {answer.error or answer.clarification}")
            continue
        if _norm(answer.rows, case.ordered) == _norm(gold, case.ordered):
            correct += 1
        else:
            failures.append(f"{case.question!r}: got {answer.rows} want {gold}")
    return EvalReport(len(cases), correct, failures)
