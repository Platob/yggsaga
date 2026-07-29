# Lineage, schemas, and demo filesystem

## End-to-end lineage

```mermaid
flowchart LR
    S[ZIP / text / custom Messages] -->|parse + retain evidence| M[(Message)]
    M -->|partition and sort per instrument| B[(Book)]
    B -->|explode local order events| O[(Order)]
    B -->|explode local executions| E[(Execution)]
    B -->|group executions by instrument + Unix| T[(Trade)]
    M --> R[Record explorer resources]
    B --> P[Trading replay resources]
    O --> A[Audit resources]
    E --> A
    T --> X[Trade analysis resource]
```

The persisted Book boundary is intentional: Order, Execution, and Trade
discovery reads Book Parquet back. Final analytical rows therefore have
physical replay provenance rather than being emitted through an unrelated
in-memory branch.

## Physical schemas

All hashes and Unix timestamps are signed int64. Prices and quantities use
`Decimal(38,18)`. Enum values are compact integers.

The canonical [persisted schema reference](schema-reference.md) lists every
field name, exact PyArrow type, nullability contract, and business
description. The Presentation page renders the same five dataset contracts
as selectable field tables.

### Message

| Group | Columns |
|---|---|
| identity | `hash`, `xhash`, `rtype`, `version` |
| time | `unix`, `cunix`, `punix`, `eunix`, `sunix`, `runix` |
| domain | `state`, `mic`, `symbol`, instrument/account/user, side, TIF |
| measures | `px`, `ccy`, `qty`, `unit` |
| evidence | FIX version/session route, byte size, `fix_tags`, `fix_errors` |
| partitions | `cat`, `instrument`, `unix_date` |

Grain: one normalized protocol role. Unique key: `(rtype, hash)`.

### Book

| Group | Columns |
|---|---|
| identity | `hash`, `xhash`, `unix`, `sunix`, `instrument_symbol` |
| book-level measures | `vwap`, `last_exec_px`, spread, reference price, imbalance |
| side measures | bid/ask count, currency, current best, last best, quantity, VWAP, last Execution price/currency |
| depth | bid/ask `OrderLimit` arrays and full live Order arrays |
| local events | bid/ask Order-event and Execution arrays |
| partitions | `instrument`, `unix_date` |

Grain: one changed or scheduled instrument state at one Unix. Unique key:
`(instrument, unix)`.

`vwap` is quantity-weighted across both live sides. `last_exec_px` uses the
one defined side-last Execution price or the mean when both are defined.

### Order and Execution

Both schemas prepend Book lineage:

`book_hash`, `book_xhash`, `book_unix`, `book_sunix`,
`book_instrument_symbol`, `book_side`.

Order then stores its complete lifecycle/ID/state/measure schema. Execution
stores its complete timestamp-local measure schema and linked Order hashes.

Grain: one Book-local event. Unique key:
`(instrument, book_unix, book_side, hash)`.

### Trade

| Group | Columns |
|---|---|
| Book lineage | Book hashes, Unix/snapshot Unix, instrument |
| identity | `hash`, `xhash`, `unix`, `cunix`, `runix` |
| measures | VWAP `px`, `ccy`, gross `qty`, `unit` |
| flow | `buy_qty`, `sell_qty`, `net_qty`, side counts |
| composition | full BUY and SELL Execution arrays |
| partitions | `instrument`, `unix_date` |

Grain: all Executions for one exact `(instrument, unix)`.

## Demo filesystem

```text
demo/
├── public/
│   ├── fix_logs.txt.zip
│   └── data/
│       ├── manifest.json
│       ├── record-index.json
│       ├── records/page-*.json
│       ├── books/{instrument}.json
│       ├── audit/
│       │   ├── index.json
│       │   ├── orders/page-*.json
│       │   └── executions/page-*.json
│       └── trades/index.json
├── data/                         # generated, Git-ignored
│   ├── message/
│   │   └── cat=market/instrument=AAPL/unix_date=2023-03-09/*.parquet
│   ├── book/
│   │   └── instrument=AAPL/unix_date=2023-03-09/*.parquet
│   ├── order/
│   │   └── instrument=AAPL/unix_date=2023-03-09/*.parquet
│   ├── execution/
│   │   └── instrument=AAPL/unix_date=2023-03-09/*.parquet
│   └── trade/
│       └── instrument=AAPL/unix_date=2023-03-09/*.parquet
├── app/
│   ├── ingestion/
│   ├── trading/
│   ├── trades/
│   ├── audit/
│   └── presentation/
├── components/
├── lib/
└── scripts/
    ├── run_pipeline.py
    └── build_demo_data.py
```

## Frontend read boundaries

- Ingestion requests the manifest, lightweight record index, then one bounded
  detail page.
- Trading requests one selected instrument Book file.
- Audit requests the final-table index, then one bounded Order/Execution page.
- Trades requests the generated Trade analysis resource.
- Refresh actions append a revision and every persisted request uses
  `cache: no-store`.
