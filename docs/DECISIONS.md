# Queryline decisions

Short records of choices that shaped the code, with the alternative that
was rejected and why. Format: context, decision, consequence.

## 1. Grammar core, LLM as injected option

Context: text-to-SQL is usually demoed as prompt-in/SQL-out, which is hard
to test and easy to overclaim.
Decision: deterministic grammar for a declared question vocabulary; an LLM
generator can be injected and is guarded identically. No LLM call exists in
this repo.
Consequence: reproducible evaluation; phrasing coverage is the honest limit.

## 2. Clarify instead of guessing

Context: "best products" / "recent performance" under-specify metric and
period.
Decision: ambiguity detection runs before parsing and returns targeted
questions; no SQL is generated.
Consequence: some answerable-in-principle questions get a question back.
That trade is deliberate: a confident wrong number costs more.

## 3. Revenue means completed orders, stated

Context: pending/refunded orders are not revenue in any finance report.
Decision: revenue filters `status='completed'` by default, the explanation
says so, and "all statuses" overrides.
Consequence: totals match business meaning; the default is auditable.

## 4. Defence-in-depth guard

Context: regex validation alone misses edge cases; engine-level denial
alone gives poor error messages.
Decision: lexical validation + table allow-list + LIMIT clamp, then a
SQLite authorizer denying non-read actions, plus `mode=ro` for files.
Consequence: three independent layers; a test proves the authorizer alone
blocks writes.

## 5. Execution accuracy over string match

Context: equivalent SQL has many spellings.
Decision: correct iff result sets match gold SQL, order-sensitive only
where ranking/time implies order.
Consequence: evaluation measures what users see; partial credit is future
work.

## 6. Chart choice by result shape

Context: chart selection is often another model guess.
Decision: deterministic rules (scalar=KPI, time=line, category+numeric=
bar, wide/many=table) with the reason returned.
Consequence: predictable UI; exotic results fall back to tables.

## 7. Stdlib only

Context: the pipeline logic is the point; dependencies would obscure it.
Decision: Python standard library only, `unittest`, Ruff for lint.
Consequence: runs anywhere Python 3.10+ runs; no framework claims to make.
