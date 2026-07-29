# Book reconstruction and analytics

## Replay

`InstrumentBookRecorder` consumes sorted Messages for one instrument.

```mermaid
flowchart TD
    A[Next Unix group] --> B[Start Book with previous live Orders]
    B --> C[Clear prior local event lists]
    C --> D[Apply Order events]
    D --> E[Apply Execution events]
    E --> F[Update alive lifecycle index]
    F --> G[Update side KPIs]
    G --> H[Emit changed Book]
    H --> I{Snapshot boundary before next event?}
    I -- yes, live Orders exist --> J[Emit event-free scheduled Book]
    I -- no --> A
    J --> A
```

Only `alive` crosses timestamps. The new Book starts with empty Order and
Execution event lists.

## Order lifecycle rules

- retry retained FIX tag 44 when typed price is absent;
- infer `CANCELLED` from quantity zero and `CREATED` from positive quantity;
- normalize terminal missing quantity to zero;
- apply `with_previous()` to inherit sparse lifecycle values;
- when price remains absent but quantity is defined, use the latest traded
  price retained by that same Book side;
- turn repeated `CREATED` into `ACTIVE`;
- skip a same-hash or otherwise unchanged update;
- reject a still-empty unknown Order with an explicit reason;
- remove terminal, rejected, zero, and consumed Orders from `alive`.

`OrderLimit` is a compact live projection containing hash, lifecycle hash,
Unix, price, quantity, and indicative flag.

## Execution rules

Execution quantity is newly filled quantity, never cumulative tag 14.
Executions are not passed through `with_previous()`.
A terminal filled Execution linked to a known Order uses the matched Order's
working price. This keeps the Book-local Execution aligned with the Order
lifecycle even when FIX `LastPx(31)` differs from the working `Price(44)`.
Each accepted priced Execution updates its side-local last Execution price
and currency. Each quantified Execution similarly updates `last_unit`.
These values carry across later Book events. Displays fall back through
side, Book, and instrument-derived price currency and quantity unit rather
than presenting unqualified `CCY` or `QTY` placeholders when a coherent
value is available.
That value crosses Book timestamps; an unpriced Execution never clears it.

When an Execution links to a live Order and no authoritative remaining
quantity is supplied, replay emits a synthetic Order update with consumed
quantity deducted. It becomes `FILLED` at zero or `PARTIALLY_FILLED`
otherwise. Synthetic events are included in the Book-local Order list.

## Side KPIs

For each side:

| KPI | Formula |
|---|---|
| active count | number of live Order lifecycles |
| best price | highest bid or lowest ask |
| last best bid/ask | latest non-null live best retained per side |
| total quantity | sum of defined live quantity |
| last Execution price/currency/unit | latest non-null Execution price, paired currency, and latest quantified Execution unit on that side |
| VWAP | `sum(price × quantity) / sum(priced quantity)` |
| Book VWAP | quantity-weighted price across both live sides |
| last Execution mean | mean of one or two defined side-last prices |

Cross-book metrics:

| KPI | Formula |
|---|---|
| signed spread | effective ask minus effective bid, using last best as fallback |
| reference price | mean of two effective bests, or the sole known side price |
| imbalance | `(bid qty - ask qty) / (bid qty + ask qty)` |

Positive spread is the normal ask-above-bid condition, zero is locked, and a
negative spread means the bid exceeds the ask and the Book is crossed. Crossed
Books do not present a reference price in the BBO replay line. One-sided Books
retain a reference price from the defined current or last-known side.

## Snapshot rules

The default frequency is one hour in Unix nanoseconds. A scheduled Book is
emitted at each exact epoch-aligned boundary strictly between events when
live Orders exist. Exact-boundary events are not duplicated. `sunix` records
the prior event state represented by the snapshot.

## Validated replay

| KPI | Result |
|---|---:|
| Event Books | 3,000 |
| Scheduled Books | 5 |
| Total unique Books | 3,005 |
| Execution events | 478 |
| Crossed Books | 26 |
| Maximum simultaneous live Orders | 5 |
| Final live Orders | 0 |
| Last Execution prices missing currency | 0 |
| Book-rejected Orders with explicit reasons | 621 |

The flattened Order and Execution datasets contain 3,000 and 478 rows,
exactly matching Book-local event lists.

## Frontend

Trading loads one instrument file at a time. It shows:

- explicit UTC replay timestamps;
- event-time OHLC candles derived from the Book reference price, with
  standard green-up/red-down and optional Asian red-up/green-down palettes;
- bid/ask ladder and indicative liquidity;
- full live Order details and lifecycle times;
- timestamp-local bid/ask Execution tapes;
- carried last-Execution price/currency labels without generic placeholders;
- explicit Book rejection reasons in side and audit modals;
- spread, one/two-sided reference price, imbalance, and operational KPIs.

The dark terminal visual system uses black surfaces, white data, red
action/ask/error signals, and green bid/success signals.
