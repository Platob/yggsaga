# Order and Execution audit

## Purpose

The Audit route verifies what downstream analysts actually query: the final
flattened `order/` and `execution/` Parquet tables. It does not reconstruct
rows from raw frontend Messages.

The browser first loads a lightweight index, then fetches one bounded detail
page only when a row is opened. Filters cover lifecycle hash, observation
hash, client/venue IDs, account, instrument, state, and side.

## Supplied MSFT lifecycle

Client order `c0114d7a` produces:

| Event UTC | Final row | State | Price | Quantity |
|---|---|---|---:|---:|
| 2023-03-09 09:44:16.207 UTC | Order | CREATED | 433.70 | 1 |
| 2023-03-09 09:44:16.360 UTC | Order | ACTIVE | 433.70 | 1 |
| 2023-03-09 09:44:42.317 UTC | Order | FILLED | 433.70 | 0 |
| 2023-03-09 09:44:42.317 UTC | Execution | FILLED | 433.70 | 1 |

The source New Order has a limit price but no quantity, so the established
priced-live-Order rule supplies quantity `1`. The acknowledgement inherits
the lifecycle price and quantity.

The fill source has neither `LastPx(31)` nor `LastQty(32)`. Raw Message
evidence remains null. During Book replay, the typed Execution is completed
from its linked Order transition:

- lifecycle quantity changes from `1` to terminal `0`;
- filled quantity is therefore `1`;
- execution price inherits the linked Order price `433.70`;
- the Ask side last traded price becomes `433.70`;
- the Order leaves live depth.

This distinction keeps acquisition evidence immutable while making the final
analytical tables complete and internally reconcilable.

## Current final-table KPIs

| KPI | Result |
|---|---:|
| Order rows | 3,000 |
| Execution rows | 478 |
| Linked Executions | 100% |
| Order/Execution event parity | valid |
| Final stale live Orders | 0 |

Price and quantity completeness are displayed from the current disk index on
the Audit page, so they refresh whenever the integration pipeline is rerun.
