# Queryline architecture

## Purpose

Turn a natural-language business question into guarded, parameterized SQL
over SQLite, execute it read-only, and return rows plus a chart choice, a
cost estimate, and a plain-English explanation. Every stage's output is
returned on the `Answer` object so a UI or auditor can inspect the chain.

## Components

| Module | Responsibility | Key types |
|---|---|---|
| `db.py` | Deterministic seeded sample DB; read-only file opener | `build_sample_db`, `open_readonly` |
| `schema.py` | Introspection (tables, columns, FKs, row counts) and schema linking with scored reasons | `Table`, `Column`, `LinkedElement` |
| `parser.py` | Ambiguity detection, intent parsing, SQL generation, optional injected LLM generator | `Intent`, `Clarification`, `Filter` |
| `guard.py` | SQL validation, LIMIT enforcement, read-only authorizer, EXPLAIN cost estimate | `ValidationResult`, `CostEstimate` |
| `analyst.py` | Orchestration, chart selection by result shape, explanation generation | `Analyst`, `Answer`, `ChartSpec` |
| `evaluation.py` | Labelled question set, execution-accuracy scoring | `EvalCase`, `EvalReport` |

## Data flow

1. `Analyst.__init__` introspects the schema, then installs the read-only
   authorizer on the connection. Introspection pragmas are allow-listed in
   the authorizer so re-introspection still works; user SQL containing
   `PRAGMA` is rejected by the guard before execution.
2. `ask()` links schema elements to the question (name/synonym/value scores).
3. The parser either returns a `Clarification` (no SQL is generated) or an
   `Intent`. Revenue defaults to completed orders; the default is recorded
   in `Intent.notes` and surfaced in the explanation.
4. `intent_to_sql` emits parameterized SQL; joins are added only when the
   metric, dimension, or filters need them.
5. The guard validates (single SELECT/WITH, keyword deny-list, table
   allow-list, LIMIT append/clamp). Injected LLM SQL takes the same path.
6. Cost is estimated from `EXPLAIN QUERY PLAN`; the query executes under
   the authorizer; chart kind is chosen from result shape.

## Invariants

- No write can execute: guard rejects lexically, authorizer denies at the
  engine, on-disk DBs can be opened `mode=ro`. A test issues a raw `DELETE`
  on the connection and expects failure.
- Filter values are bound parameters, never string-interpolated.
- Ambiguous questions produce clarification, never SQL.
- Defaults are stated, not silent (revenue/completed).
- Cost figures are labelled approximations: SQLite plans carry no row
  estimates, so scans are priced at table row count, index searches at a
  flat allowance.

## Extension points

- **LLM generation:** pass `llm_fn` to `ask()`; output is untrusted and
  guarded identically. `QUERYLINE_LLM_API_KEY` only gates your wiring.
- **New metrics/dimensions:** extend `METRICS`/`DIMENSIONS`/`KNOWN_VALUES`
  in `parser.py` and add evaluation cases.
- **New dialect:** `guard.py` and the `strftime` usage in `parser.py` are
  the dialect-sensitive seams.

## Failure modes

- Unknown vocabulary -> clarification (by design).
- Known words, wrong intent (e.g. "sales" meaning units) -> wrong metric;
  mitigation is the explanation + linked-schema display, and evaluation
  cases for phrasings that matter.
- Cost estimate misprices skewed data; it is a pre-execution signal, not a
  guarantee. Pair with a statement timeout in production.
