import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from queryline import (  # noqa: E402
    Analyst,
    build_sample_db,
    choose_chart,
    introspect,
    link_schema,
    parse_intent,
    run_evaluation,
    validate_sql,
)
from queryline.parser import Clarification  # noqa: E402


class QuerylineTests(unittest.TestCase):
    def setUp(self):
        self.conn = build_sample_db()
        self.analyst = Analyst(self.conn)

    def test_introspection_finds_tables_columns_fks(self):
        schema = introspect(build_sample_db())
        self.assertEqual(set(schema), {"customers", "products", "orders"})
        self.assertEqual(schema["orders"].row_count, 30)
        self.assertIn(("customer_id", "customers", "id"), schema["orders"].foreign_keys)

    def test_linking_ranks_region_column_for_region_question(self):
        schema = introspect(self.conn)
        linked = link_schema("revenue by region", schema, self.conn)
        cols = [(e.table, e.column) for e in linked if e.kind == "column"]
        self.assertIn(("customers", "region"), cols)

    def test_linking_value_mention(self):
        linked = link_schema("revenue in the North", introspect(self.conn), self.conn)
        reasons = [r for e in linked for r in e.reasons]
        self.assertTrue(any("North" in r for r in reasons))

    def test_revenue_by_region_executes_and_sums_to_total(self):
        by_region = self.analyst.ask("Revenue by region")
        total = self.analyst.ask("What is the total revenue?")
        self.assertAlmostEqual(sum(r[1] for r in by_region.rows), total.rows[0][0], places=2)
        self.assertEqual(by_region.chart.kind, "bar")

    def test_top_n_limit_and_order(self):
        a = self.analyst.ask("Top 3 products by revenue")
        self.assertEqual(len(a.rows), 3)
        self.assertGreaterEqual(a.rows[0][1], a.rows[1][1])

    def test_monthly_trend_is_line_chart_sorted(self):
        a = self.analyst.ask("Monthly revenue trend")
        self.assertEqual(a.chart.kind, "line")
        months = [r[0] for r in a.rows]
        self.assertEqual(months, sorted(months))

    def test_scalar_is_kpi(self):
        a = self.analyst.ask("How many orders in 2024?")
        self.assertEqual(a.chart.kind, "kpi")
        self.assertEqual(a.rows[0][0], 27)

    def test_ambiguous_best_asks_clarification(self):
        a = self.analyst.ask("Show me the best products")
        self.assertTrue(a.clarification)
        self.assertIsNone(a.sql)

    def test_recent_performance_asks_two_questions(self):
        a = self.analyst.ask("What is recent performance?")
        self.assertGreaterEqual(len(a.clarification), 2)

    def test_unknown_metric_asks_clarification(self):
        self.assertIsInstance(parse_intent("Tell me about the company"), Clarification)

    def test_guard_rejects_writes_and_stacking(self):
        for sql in ["DELETE FROM orders", "UPDATE orders SET quantity=1",
                    "SELECT * FROM orders; DROP TABLE orders",
                    "INSERT INTO orders VALUES (1,1,1,'2024-01-01',1,1,'x')",
                    "SELECT * FROM orders -- comment"]:
            self.assertFalse(validate_sql(sql, {"orders"}).ok, sql)

    def test_guard_rejects_unknown_table(self):
        self.assertFalse(validate_sql("SELECT * FROM secrets", {"orders"}).ok)

    def test_guard_appends_and_clamps_limit(self):
        v = validate_sql("SELECT * FROM orders", {"orders"})
        self.assertIn("LIMIT 100", v.sql)
        v2 = validate_sql("SELECT * FROM orders LIMIT 99999", {"orders"})
        self.assertIn("LIMIT 1000", v2.sql)

    def test_authorizer_blocks_write_even_bypassing_guard(self):
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("DELETE FROM orders WHERE id=1")

    def test_filters_are_parameterized(self):
        a = self.analyst.ask("Revenue in the North region in 2024")
        self.assertIn("?", a.sql)
        self.assertIn("North", a.params)
        self.assertNotIn("North", a.sql)

    def test_revenue_defaults_to_completed_and_says_so(self):
        a = self.analyst.ask("Total revenue")
        self.assertIn("completed", a.explanation)

    def test_all_statuses_overrides_default(self):
        a = self.analyst.ask("Total revenue for all statuses")
        self.assertNotIn("completed", a.params)

    def test_bottom_n_ascending(self):
        a = self.analyst.ask("Bottom 2 customers by revenue")
        self.assertEqual(len(a.rows), 2)
        self.assertLessEqual(a.rows[0][1], a.rows[1][1])

    def test_cost_estimate_present_with_plan(self):
        a = self.analyst.ask("Revenue by category")
        self.assertTrue(a.cost.plan_lines)
        self.assertIn(a.cost.verdict, {"cheap", "moderate", "expensive"})

    def test_chart_table_for_wide_result(self):
        spec = choose_chart(["a", "b", "c"], [(1, 2, 3)], None)
        self.assertEqual(spec.kind, "table")

    def test_chart_table_for_many_categories(self):
        rows = [(f"c{i}", i) for i in range(40)]
        self.assertEqual(choose_chart(["c", "v"], rows, "region").kind, "table")

    def test_injected_llm_sql_still_guarded(self):
        a = self.analyst.ask("anything", llm_fn=lambda q: "DROP TABLE orders")
        self.assertIsNotNone(a.error)

    def test_injected_llm_valid_sql_runs(self):
        a = self.analyst.ask("anything", llm_fn=lambda q: "SELECT COUNT(*) FROM orders")
        self.assertEqual(a.rows[0][0], 30)

    def test_evaluation_execution_accuracy(self):
        report = run_evaluation(build_sample_db())
        self.assertEqual(report.total, 14)
        self.assertGreaterEqual(report.execution_accuracy, 0.9, report.failures)

    def test_empty_question_clarifies(self):
        a = self.analyst.ask("")
        self.assertTrue(a.clarification)

    def test_quantity_filter(self):
        a = self.analyst.ask("How many orders with quantity over 10?")
        self.assertIn(12, a.params) if False else self.assertIn(10, a.params)
        self.assertGreater(a.rows[0][0], 0)


if __name__ == "__main__":
    unittest.main()
