#!/usr/bin/env python3
"""Queryline demo: real questions against the seeded SQLite sample DB."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
from queryline import Analyst, build_sample_db, run_evaluation  # noqa: E402

QUESTIONS = [
    "Revenue by region",
    "Top 3 products by revenue",
    "Monthly revenue trend",
    "How many orders by status?",
    "Revenue in the North region in 2024",
    "Show me the best products",
    "What is recent performance?",
]


def main() -> None:
    conn = build_sample_db()
    analyst = Analyst(conn)
    print("Queryline demo — sample DB: customers(8) products(6) orders(30), seeded in code")
    for q in QUESTIONS:
        a = analyst.ask(q)
        print(f"\nQ: {q}")
        if a.clarification:
            for c in a.clarification:
                print(f"  clarification: {c}")
            continue
        print(f"  SQL: {a.sql}  params={a.params}")
        print(f"  linked: {[(e.table, e.column, e.score) for e in a.linked[:4]]}")
        print(f"  cost: verdict={a.cost.verdict} est_rows_scanned={a.cost.estimated_rows_scanned} "
              f"full_scans={a.cost.full_scans} plan={a.cost.plan_lines}")
        print(f"  chart: {a.chart.kind} ({a.chart.reason})")
        for row in a.rows[:6]:
            print(f"    {row}")
        print(f"  explanation: {a.explanation}")
    print("\nGuard demo — write attempt through the raw-SQL path:")
    bad = analyst.run_sql("DELETE FROM orders WHERE id = 1")
    print(f"  DELETE -> error: {bad.error}")
    bad2 = analyst.run_sql("SELECT * FROM orders; DROP TABLE orders")
    print(f"  stacked DROP -> error: {bad2.error}")
    report = run_evaluation(build_sample_db())
    print(f"\nEvaluation: execution accuracy {report.correct}/{report.total} "
          f"= {report.execution_accuracy:.1%} on the bundled labelled set")
    for f in report.failures:
        print(f"  FAIL {f}")


if __name__ == "__main__":
    main()
