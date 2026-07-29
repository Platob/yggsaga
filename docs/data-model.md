# Data modelization

## Model hierarchy

```mermaid
classDiagram
    Record <|-- Message
    Record <|-- Operation
    Operation <|-- Order
    Operation <|-- Execution
    Operation <|-- Trade
    Operation <|-- BookSide
    Operation <|-- Book
    Record <|-- Referential
    Referential <|-- Account
    Referential <|-- User
    Referential <|-- Security
    Referential <|-- Instrument
    Book *-- BookSide
    BookSide o-- Order
    BookSide o-- Execution
    BookSide *-- OrderLimit
```

## Common record fields

| Group | Fields |
|---|---|
| identity | `hash`, `xhash`, `version` |
| time | `unix`, `cunix`, `punix`, `eunix`, `sunix`, `runix` |
| state | `state`, `mic`, `symbol` |

Times are Unix nanoseconds. `replace()` does not increment version.
`with_previous()` links a changed lifecycle version and returns `None` for a
no-op. `to_snapshot()` records the represented event in `sunix`.

## Message

Message is the raw structured layer:

| Group | Fields |
|---|---|
| type | `rtype` |
| routing | sender and target session |
| references | instrument, account, user |
| operation | side, TIF, price, currency, quantity, unit |
| quality | byte size, repeated `fix_tags`, tag-keyed `fix_errors` |

Persisting `rtype` prevents downstream consumers from reinterpreting FIX
`MsgType(35)`.

## Order and Execution

Order adds:

- `order_id`, `client_id`, `venue_id`;
- `reject_reason`;
- `indicative`, hidden quantity, and execution links.

An unknown Order with quantity zero becomes `CANCELLED`; a positive quantity
becomes `CREATED`. Repeated creation becomes `ACTIVE`. A terminal Order with
missing quantity becomes zero. After inheritance, a record still missing
price, quantity, and lifecycle state becomes `REJECTED` with a reason.

Execution stores linked Order hashes and remains a timestamp-local fact; it
does not inherit a previous Execution. For a terminal fill, Book replay uses
the linked Order's working price when available, while the raw Message retains
the source FIX fill price for audit.

## Trade

Trade is a derived `Operation` composed after Book replay. One Trade groups
all Executions that share the same `instrument_symbol` and exact Unix
nanosecond. It retains the component Executions and derives:

- BUY and SELL Execution collections and counts;
- BUY, SELL, gross, and signed quantities;
- quantity-weighted price when quantity exists;
- coherent currency and quantity unit when the components agree;
- parent Book provenance in the persisted discovery table.

Exact-time grouping is deterministic but is not presented as economic
matching when the source does not provide a shared trade identifier.

## Book

`BookSide.orders` and `BookSide.executions` are local event lists.
`BookSide.alive` contains only the latest live Order per lifecycle in
side-aware best-price priority.
`BookSide.last_px`, `last_ccy`, and `last_unit` retain the latest Execution
price, its price currency, and the latest quantified Execution unit for that
side. They are carried between timestamps and complete sparse Orders without
mixing price and quantity dimensions.
`BookSide.last_best_px` separately retains the latest non-null live best for
that side. `best_px()` remains the current live best, while
`effective_best_px()` falls back to the retained value without creating
synthetic depth.

At Book level, `vwap()` weights every priced live Order across both sides.
`last_exec_px()` returns the mean of defined side-last Execution prices: one
defined side returns that price; two sides return their arithmetic mean.
`reference_px()` averages the effective bid and ask, or returns the sole known
side price when only one has ever been defined.
`spread()` is directional: effective ask minus effective bid. A negative value
therefore states that the bid exceeds the ask and the Book is crossed; zero is
locked and a positive value is the normal ask-above-bid condition.

One Book row contains:

| Group | Columns |
|---|---|
| identity | hash, xhash, Unix, snapshot Unix, instrument |
| bid/ask KPIs | count, currency, unit, best price, last best, total quantity, VWAP, last Execution price/currency/unit |
| book KPIs | cross-side VWAP and side-last Execution mean price |
| cross KPIs | current-or-last-best spread, reference price, imbalance |
| compact depth | bid/ask `OrderLimit` lists |
| full live state | bid/ask live Order structs |
| local events | bid/ask Order and Execution structs |

Scheduled Books retain live state but contain empty local-event lists.

## Persisted table structure

| Dataset | Grain | Schema focus | Hive partitions |
|---|---|---|---|
| Message | one normalized observation role | typed fields plus FIX evidence | `cat/instrument/unix_date` |
| Book | one instrument state at one Unix | depth, KPIs, live state, local events | `instrument/unix_date` |
| Order | one Book-local Order event | full Order plus Book provenance | `instrument/unix_date` |
| Execution | one Book-local Execution | full Execution plus Book provenance | `instrument/unix_date` |
| Trade | one instrument and exact Execution Unix | BUY/SELL compositions and flow KPIs plus Book provenance | `instrument/unix_date` |

The flattened tables add:

- `book_hash`, `book_xhash`;
- `book_unix`, `book_sunix`;
- `book_instrument_symbol`, `book_side`.

Live carried Orders are not exploded, preventing the Order table from
repeating unchanged state at every snapshot.

## Physical types

- hashes and timestamps: signed int64;
- price and quantity analytics: `Decimal(38,18)`;
- enums: integer-backed compact values;
- repeated links/tags: Arrow lists or maps;
- nullable source semantics remain nullable.

This layout is directly readable by PyArrow, Polars, and Spark. See the
[persisted schema reference](schema-reference.md) for tables containing every
field name, physical type, nullability rule, and business description.
