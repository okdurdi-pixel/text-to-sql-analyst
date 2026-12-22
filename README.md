# Queryline — natural-language analytics over SQLite

![Python](https://img.shields.io/badge/python-3.10%2B-18181b)
![Dependencies](https://img.shields.io/badge/runtime%20deps-none-0f766e)
![Tests](https://img.shields.io/badge/tests-26%20passing-0f766e)
![License](https://img.shields.io/badge/license-MIT-18181b)

Ask a business question in plain English, get back the SQL, the rows, a chart
choice, a cost estimate, and an explanation — with every intermediate step
inspectable. Queryline is a deterministic, grammar-based text-to-SQL pipeline
over a real (seeded) SQLite database, built to show the parts of a production
NL-analytics system that matter most: schema linking, a read-only SQL guard,
ambiguity handling, and execution-accuracy evaluation.

**Honesty note.** The core is rule/grammar-based; no LLM is called and none is
claimed. An LLM generator can be injected (`Analyst.ask(q, llm_fn=...)`,
env-gated by `QUERYLINE_LLM_API_KEY` in your own wiring) and its output goes
through the same guard as grammar-generated SQL. The sample database is seeded
in code (8 customers, 6 products, 30 orders) so every number below is
reproducible. Evaluation numbers measure this grammar on the bundled labelled
set, not text-to-SQL in general.

## Why this exists

Text-to-SQL demos usually show a prompt and a result. Production systems fail
elsewhere:

- the model picks the wrong table/column (schema linking),
- generated SQL writes, stacks statements, or scans everything (guard + cost),
- the question is ambiguous and the system guesses a confident wrong number
  (clarification),
- nobody measures correctness beyond "looked right once" (execution accuracy).

Queryline implements each of those layers as small, tested, stdlib-only
Python, so the design decisions are readable in an afternoon and portable to
a real warehouse.

## Feature matrix

| Capability | Implementation | Where |
|---|---|---|
| Schema introspection | `sqlite_master` + `PRAGMA table_info/foreign_key_list`, row counts | `schema.py` |
| Schema linking | lexical scoring: name 3.0, synonym 2.0, distinct-value mention 2.5, with reasons | `schema.py` |
| Intent parsing | grammar for metrics, dimensions, value/time filters, top/bottom-N | `parser.py` |
| SQL generation | parameterized SQL from structured intent; joins derived from need | `parser.py` |
| Ambiguity clarification | vague superlatives, "recent", "performance", bare "average" ask instead of guessing | `parser.py` |
| SQL validation | single SELECT/WITH, keyword deny-list, table allow-list, LIMIT append/clamp | `guard.py` |
| Read-only execution | SQLite authorizer denies every non-read action at the engine | `guard.py` |
| Cost estimation | `EXPLAIN QUERY PLAN` scan/search analysis, labelled approximation | `guard.py` |
| Chart selection | by result shape: scalar→KPI, time→line, category+numeric→bar, else table | `analyst.py` |
| Result explanation | generated from intent: metric, grouping, filters, defaults stated | `analyst.py` |
| Evaluation | execution accuracy vs gold SQL result sets, order-aware where ranking matters | `evaluation.py` |
| Web demo | self-contained `web/index.html`, JS re-implementation over the same rows | `web/` |

Supported question shapes include revenue / order count / customer count /
units / average order value, grouped by region, segment, country, customer,
category, product, status, month, or year, filtered by known dimension values
and year, with top/bottom-N. Anything outside the grammar gets a
clarification question, not a hallucinated query.

## Architecture

```mermaid
flowchart LR
    Q[Question] --> L[Schema linking]
    DB[(SQLite sample DB)] --> I[Introspection]
    I --> L
    L --> P[Intent parser]
    P -->|ambiguous| C[Clarification questions]
    P --> G[SQL generation]
    G --> V[Guard: validate + LIMIT]
    V --> E[EXPLAIN cost estimate]
    V --> X[Read-only execution]
    X --> A[Answer: rows + chart + explanation]
```

```mermaid
sequenceDiagram
    participant U as User
    participant A as Analyst
    participant S as Schema linker
    participant P as Parser
    participant G as Guard
    participant DB as SQLite (authorizer)
    U->>A: "Revenue by region"
    A->>S: score tables/columns vs question
    S-->>A: customers.region 5.0, orders.unit_price 2.0, ...
    A->>P: parse intent
    alt ambiguous
        P-->>U: clarification questions, no SQL
    else clear
        P-->>A: intent + parameterized SQL
        A->>G: validate (SELECT-only, allow-list, LIMIT)
        G-->>A: approved SQL
        A->>DB: EXPLAIN QUERY PLAN, then execute
        DB-->>A: rows
        A-->>U: SQL, rows, chart spec, cost, explanation
    end
```

## Quickstart

No dependencies beyond Python 3.10+.

```bash
git clone <this-repo> && cd text-to-sql-analyst
python3 demo.py                      # questions, guard demo, evaluation
python3 -m unittest discover -s tests -v
make web                             # http://localhost:8000 — interactive demo
```

Use it as a library:

```python
import sys; sys.path.insert(0, "src")
from queryline import Analyst, build_sample_db

analyst = Analyst(build_sample_db())
answer = analyst.ask("Top 3 products by revenue")
print(answer.sql, answer.params)
print(answer.rows)          # [('Sensor Kit', 9536.0), ...]
print(answer.chart.kind)    # 'bar'
print(answer.explanation)
print(analyst.ask("Show me the best products").clarification)
```

Point it at your own SQLite file with `open_readonly(path)` — the connection
is opened `mode=ro` and the authorizer still applies. Note the grammar's
metric/dimension vocabulary targets the sample schema; extending it means
editing the maps in `parser.py`, which is deliberate (see Tradeoffs).

## Demo output (captured)

Real output from `python3 demo.py` in this repo, trimmed:

```text
Queryline demo — sample DB: customers(8) products(6) orders(30), seeded in code

Q: Revenue by region
  SQL: SELECT c.region AS region, ROUND(SUM(o.quantity * o.unit_price), 2) AS revenue FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.status = ? GROUP BY c.region ORDER BY revenue DESC LIMIT 100  params=('completed',)
  linked: [('customers', 'region', 5.0), ('customers', None, 2.5), ('orders', 'unit_price', 2.0), ('products', 'unit_price', 2.0)]
  cost: verdict=cheap est_rows_scanned=40 full_scans=['o'] plan=['SCAN o', 'SEARCH c USING INTEGER PRIMARY KEY (rowid=?)', 'USE TEMP B-TREE FOR GROUP BY', 'USE TEMP B-TREE FOR ORDER BY']
  chart: bar (categorical dimension with numeric metric)
    ('North', 14009.0)
    ('West', 9447.0)
    ('South', 7409.0)
    ('East', 5021.0)
...
  explanation: Computed number of orders grouped by status. Returned 3 row(s); top row is completed = 28.

Q: Revenue in the North region in 2024
  SQL: SELECT ROUND(SUM(o.quantity * o.unit_price), 2) AS revenue FROM orders o JOIN customers c ON c.id = o.customer_id WHERE c.region = ? AND o.status = ? AND strftime('%Y', o.order_date) = ? LIMIT 100  params=('North', 'completed', '2024')
  linked: [('customers', 'region', 7.5), ('customers', None, 3.75), ('orders', 'unit_price', 2.0), ('products', 'unit_price', 2.0)]
  cost: verdict=cheap est_rows_scanned=20 full_scans=[] plan=['SEARCH c USING COVERING INDEX idx_customers_region (region=?)', 'SEARCH o USING INDEX idx_orders_customer (customer_id=?)']
  chart: kpi (single scalar result)
    (13211.0,)
  explanation: Computed total revenue filtered to region = North, status = completed (default for revenue), year = 2024. Returned 1 row(s). Revenue counts completed orders only; say 'all statuses' to include pending/refunded.

Q: Show me the best products
  clarification: Best by which metric — revenue, order count, or units sold?

Q: What is recent performance?
  clarification: What period counts as recent — e.g. last 30 days, or a specific year?
  clarification: Which measure of performance — revenue, orders, or average order value?

Guard demo — write attempt through the raw-SQL path:
  DELETE -> error: SQL rejected by guard: only SELECT (or WITH ... SELECT) queries are allowed; forbidden keyword(s): delete
  stacked DROP -> error: SQL rejected by guard: multiple statements are not allowed; forbidden keyword(s): drop

Evaluation: execution accuracy 14/14 = 100.0% on the bundled labelled set
```

## Evaluation and local benchmark (labelled)

- **Execution accuracy: 14/14 (100%)** on the bundled labelled set
  (`evaluation.py`), where generated SQL must return the same result set as
  hand-written gold SQL. This measures grammar coverage of the question
  shapes the set contains — it is not a Spider/BIRD-style benchmark and
  would not transfer to arbitrary schemas or phrasings.
- **Latency:** median `Analyst.ask` ≈ 0.4 ms over 200 calls across 4 question
  shapes, measured locally in the build workspace on shared CPU (p95 was
  noisy under load and is not quoted). The point is that linking + parsing +
  guard + EXPLAIN add negligible overhead next to any real warehouse query.
- **Tests:** 26 unit tests, all passing, covering guard rejections, the
  authorizer blocking a write that bypasses the guard, parameterization,
  clarification paths, chart rules, and evaluation.

## Tradeoffs

| Decision | Chosen | Alternative | Why |
|---|---|---|---|
| SQL generation | deterministic grammar | LLM-first | reproducible, testable, zero cost; LLM is an injectable option behind the same guard |
| Ambiguity | ask clarification | best-guess SQL | a wrong confident number is worse than a question |
| Revenue default | completed orders only, stated in explanation | all statuses | matches business meaning; `all statuses` overrides |
| Guard | lexical validation + engine authorizer | validation only | defence in depth; authorizer catches what regexes miss |
| Cost model | EXPLAIN plan heuristics | query timeout only | surfaces full scans before execution; labelled approximation |
| Schema scope | vocabulary maps in code | fully generic NL | honest scope; generic phrasing is what the LLM hook is for |

## Production mapping

| Here | Production equivalent |
|---|---|
| Seeded SQLite + introspection | Warehouse information schema + semantic layer / metrics catalog |
| Lexical schema linking | Embedding retrieval over table/column descriptions + value dictionaries |
| Grammar parser | LLM generation constrained to the semantic layer, or grammar for known intents |
| Guard + authorizer | Read-only warehouse role, query governor, row/time limits, audit log |
| EXPLAIN heuristic | Warehouse query planner estimates + cost-based rejection |
| Clarification questions | Same pattern: ask when metric/dimension/time is under-specified |
| Execution-accuracy set | Golden-question regression suite run in CI on every prompt/model change |
| Chart-by-shape | Same rule in the BI layer; keep it deterministic |

## Security

- Only a single `SELECT`/`WITH` statement passes; write/DDL keywords, comments,
  and stacked statements are rejected before execution.
- Tables must be in the introspected allow-list; `LIMIT` is appended or
  clamped to 1000.
- Execution runs under a SQLite authorizer that denies every non-read action,
  and on-disk databases can be opened read-only (`mode=ro`).
- Filter values are always bound parameters, never interpolated.
- Injected LLM SQL is treated as untrusted and passes the identical guard.
- No secrets are required; `.env.example` documents the optional LLM gate.

## Roadmap

- [ ] Generic metric/dimension discovery from any schema (less hand-mapped vocabulary)
- [ ] Multi-turn follow-ups ("now break that down by month") with intent state
- [ ] Join-path search over FK graphs for wider schemas
- [ ] Result-set diffing in evaluation (partial credit, column-order tolerance)
- [ ] Optional LLM generator adapter with the same guard + eval harness
- [ ] Postgres dialect for `EXPLAIN (FORMAT JSON)` cost estimates

## Interview Q&A

**1. Why not just send the schema to an LLM?**
That works until it doesn't: wrong joins, silent guesses on ambiguous
questions, and no regression signal. The layers here — linking, guard,
clarification, execution-accuracy eval — are exactly what you'd wrap around
an LLM anyway, so I built and tested them with a deterministic generator
first. The LLM becomes a replaceable component behind the guard.

**2. How do you stop generated SQL from mutating data?**
Three layers: lexical validation (single SELECT, deny-list, table
allow-list, LIMIT), parameterized values, and a SQLite authorizer that
denies non-read actions at the engine. A test proves a `DELETE` issued
directly on the connection fails even if validation were bypassed. In
production the authorizer becomes a read-only warehouse role.

**3. What is execution accuracy and why use it?**
Generated SQL is correct if its result set equals the gold query's result
set. String match punishes equivalent SQL; execution accuracy measures what
the user sees. I make it order-sensitive only where the question implies
ranking (top-N, time series).

**4. How does schema linking work, and where does it break?**
Lexical scoring with reasons: exact names, synonyms, and distinct-value
mentions ("North" → `customers.region`). It breaks on vocabulary the maps
don't know; the production version is embedding retrieval over column
descriptions plus value dictionaries, keeping the same scored, inspectable
output.

**5. When does the system refuse to answer?**
When the question under-specifies metric, period, or meaning — "best
products", "recent performance", bare "average". It returns targeted
clarification questions and generates no SQL. Defaults that are safe
(revenue = completed orders) are applied but always stated in the
explanation.

## Repository layout

```text
src/queryline/   db.py schema.py parser.py guard.py analyst.py evaluation.py
tests/           26 unit tests (unittest, stdlib)
web/index.html   self-contained interactive demo
demo.py          CLI demo + guard demo + evaluation
docs/            ARCHITECTURE.md, DECISIONS.md
```

## License

MIT — see `LICENSE`. Built by Om Durdi.
