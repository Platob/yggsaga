# Trade analysis

## Purpose

Execution rows are useful individually, but analysts also need the flow that
occurred at one transaction instant. Saga creates a `Trade` after Book replay
by grouping every Execution with the same:

- `instrument_symbol`;
- event `unix` nanosecond.

This is a deterministic transaction-time composition. It does not infer an
economic match across different timestamps when no shared trade identifier
exists.

## Model

`Trade(Operation)` contains the component `executions: list[Execution]`.
Its builder validates a non-empty group with one instrument and one Unix,
then derives:

| Field | Rule |
|---|---|
| `hash`, `xhash` | stable hash of instrument, Unix, and sorted Execution hashes |
| `px` | quantity-weighted average; arithmetic mean when only prices exist |
| `qty` | sum of defined component quantities |
| `side` | BUY, SELL, or BUY_SELL when both occur |
| `ccy`, `unit` | retained only when all defined components agree |
| `state` | FILLED |

The persisted Trade table also exposes `buy_qty`, `sell_qty`, `net_qty`,
counts, separate BUY/SELL Execution structs, and parent Book provenance.

## Pipeline position

```mermaid
flowchart LR
    A[(Book Parquet)] --> B[Read timestamp-local events]
    B --> C[Order writer]
    B --> D[Execution writer]
    B --> E[Trade composer]
    C --> F[(order/)]
    D --> G[(execution/)]
    E --> H[(trade/)]
```

All three branches run in parallel. Trade composition parity requires the
total nested BUY plus SELL Executions to equal the flattened Execution row
count.

## Demonstration result

| KPI | Result |
|---|---:|
| Execution rows | 478 |
| Trade rows | 478 |
| BUY-only Trade instants | 246 |
| SELL-only Trade instants | 232 |
| Exact-Unix two-sided instants | 0 |
| Total Execution quantity | 57,483 |

The absence of two-sided exact-Unix groups is preserved as an observed result.
Saga does not widen the window just to manufacture paired trades.

## Frontend

The `/trades` page reads the generated Trade resource from disk with
`cache: no-store`. It supports:

- instrument and exchange-shape filters;
- hash, lifecycle, and instrument search;
- BUY, SELL, and signed quantity KPIs;
- UTC transaction-time tape;
- modal inspection of component Executions, currency/unit values, Book hash,
  and linked Order lifecycle hashes.

