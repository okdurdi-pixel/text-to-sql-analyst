"""Queryline — natural-language analytics over SQLite with a guarded,
inspectable pipeline: schema linking, grammar-based intent parsing,
read-only SQL validation, EXPLAIN cost estimation, chart selection,
ambiguity clarification, and execution-accuracy evaluation."""
from .analyst import Analyst, Answer, ChartSpec, choose_chart
from .db import build_sample_db, open_readonly
from .evaluation import EVAL_SET, EvalReport, run_evaluation
from .guard import estimate_cost, validate_sql
from .parser import Clarification, Intent, generate_sql, parse_intent
from .schema import introspect, link_schema

__version__ = "0.1.0"
__all__ = ["Analyst", "Answer", "ChartSpec", "choose_chart", "build_sample_db",
           "open_readonly", "EVAL_SET", "EvalReport", "run_evaluation",
           "estimate_cost", "validate_sql", "Clarification", "Intent",
           "generate_sql", "parse_intent", "introspect", "link_schema"]
