# Business understanding

## Objective

Saga creates a generic, auditable representation of time-oriented trading
records from captured FIX traffic. The first delivery focuses on raw
Messages, typed market operations, deterministic Books, and analytical Order
and Execution tables.

## Business questions

- What did the venue or client send?
- Which fields were parsed and which failed?
- Which normalized records belong to the same lifecycle?
- What was live on each side of an instrument at a UTC instant?
- Which Orders and Executions can analysts query directly?
- Did ingestion, normalization, replay, and publication preserve row parity?

## Consumers

| Consumer | Primary use |
|---|---|
| operations | monitor runs, partitions, errors, and freshness |
| data engineering | validate completeness, uniqueness, and event parity |
| quantitative analysis | replay depth and calculate liquidity KPIs |
| audit/compliance | trace typed values to repeated raw FIX tags |

## Key decisions

1. Preserve every non-empty observation unless its `(rtype, hash)` already
   exists.
2. Keep raw repeated tags and explicit tag-level errors.
3. Separate observation identity (`hash`) from lifecycle identity (`xhash`).
4. Normalize execution sources into paired Order and Execution roles.
5. Split two-sided events into independent buy and sell observations.
6. Use tag 60 as event time and tag 52 as creation time when available.
7. Carry only the latest live Order version between Book timestamps.
8. Exclude terminal, rejected, zero-quantity, and consumed Orders from depth.
9. Keep Order and Execution event lists local to one Book timestamp.
10. Generate scheduled Books only while live Orders exist and never repeat
    events in them.
11. Build flat Order and Execution tables from persisted Books, not by
    independently reinterpreting Messages.
12. Replace matching Parquet partitions on rerun.

## Scope

Included:

- ZIP-backed FIX 4.2/4.4 capture loading;
- observed TT execution-report semantics;
- normalized Message, Order, Execution, Book, and referential models;
- Arrow/Parquet persistence and optional Spark parsing transport;
- browser monitoring and Book replay.

Not claimed:

- full support for every FIX dialect;
- exchange-certified matching-engine behavior;
- live connectivity or order entry;
- a complete MIC/security-master registry.

## Acceptance criteria

The checked demonstration must have:

- 100% persisted `(rtype, hash)` uniqueness;
- unique `(instrument, unix)` Books;
- no event repetition in scheduled Books;
- one live Order per lifecycle;
- no stale final live Orders;
- flat Order/Execution totals equal to nested Book events;
- unique `(instrument, book_unix, book_side, hash)` discovery keys;
- passing Python tests, TypeScript checks, integration validation, and
  production build.
