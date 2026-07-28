# Data acquisition and environment

## Data source and loading

The demonstration source is `demo/public/fix_logs.txt.zip`: 3,000 non-empty
FIX log rows totaling 662,065 bytes.

`MessageRecorder` accepts:

- ZIP or plain text file paths;
- complete ZIP or text contents as bytes/strings;
- structured custom `Message` lists through `add_messages()`;
- deterministic generated Messages through `randomize_messages()`.

ZIP structure is detected from the source; non-ZIP inputs are streamed as
text lines. Archives are never extracted to a working directory. Custom and
generated Messages are merged with file inputs before the same half-open time
filter, `(rtype, hash)` deduplication, deterministic sort, Arrow batching, and
Parquet flush. A recorder can therefore persist only a custom list or combine
it with any number of files. `row_size` and `byte_size` bound batches
independently.

## Parsing decisions

| Concern | Rule |
|---|---|
| protocol | retain `BeginString(8)` as FIX version |
| event time | `TransactTime(60)`, then explicit external value |
| creation time | `SendingTime(52)`, then event time |
| session route | `SenderCompID(49)` and `TargetCompID(56)` |
| instrument | security identifiers, then `Symbol(55)` |
| side | tag 54 normalized to BUY, SELL, or supported cross meaning |
| order price | `Price(44)`, then stop/quote-specific candidates |
| execution price | `LastPx(31)`, then TT fill-group prices |
| order quantity | `LeavesQty(151)`, then non-negative `OrderQty(38)-CumQty(14)` |
| execution quantity | `LastQty(32)`, then TT fill-group quantities |
| quantity unit | tag 996, then base currency/share/contract inference |
| identifiers | order, client, venue, execution, account, and party tags |
| evidence | retain repeated `fix_tags` and non-destructive `fix_errors` |

`CumQty(14)` is cumulative and is never treated as a new execution quantity.
After all quantity candidates, a priced Execution defaults to `1`; a live
priced Order defaults to `1`; a terminal Order with missing quantity always
becomes `0`, even without price.

Execution reports are typed as Executions only when FIX execution status or
fill fields indicate a fill/trade. Each accepted execution source also emits
its Order lifecycle role. A buy/sell cross is split into independent sides.

## Parallel pipeline

```mermaid
flowchart TD
    A[ZIP / text / custom Message list] --> B[Parse or validate Message fields]
    B --> C[Instrument router]

    C --> AAPL
    C --> BTC
    C --> FX

    subgraph AAPL[AAPL worker]
      A1[Normalize] --> A2[Message partition]
      A2 --> A3[Book replay]
      A3 --> A4[Order table - parallel]
      A3 --> A5[Execution table - parallel]
      A3 --> A6[Trade table - parallel]
    end

    subgraph BTC[BTCUSD worker]
      B1[Normalize] --> B2[Message partition]
      B2 --> B3[Book replay]
      B3 --> B4[Order table - parallel]
      B3 --> B5[Execution table - parallel]
      B3 --> B6[Trade table - parallel]
    end

    subgraph FX[Other instrument workers]
      C1[Same independent stages]
    end
```

Instrument isolation is the scalability boundary: normalization, sorted
replay, and final event-table materialization can progress independently.
The browser graph exposes every worker and row count.

## Persistence

### Message

```text
demo/data/message/
└── cat=market/
    └── instrument=AAPL/
        └── unix_date=2023-03-09/
            └── part-*.parquet
```

The recorder filters with the half-open interval
`start_unix <= unix < end_unix`, deduplicates by `(rtype, hash)`, and sorts
by Unix, record type, side-aware price, descending quantity, and stable
source order.

### Book

`BookRecorder` discovers market instrument paths, scans date paths in order,
pushes the Unix filter into Arrow, and replays one instrument at a time.

```text
demo/data/book/instrument=AAPL/unix_date=2023-03-09/
```

### Order, Execution, and Trade discovery

`BookDiscoveryRecorder` reads Book Parquet back and explodes only:

- `bid_order_events` and `ask_order_events` into `demo/data/order/`;
- `bid_executions` and `ask_executions` into `demo/data/execution/`.
- all executions sharing an instrument and exact event Unix into
  `demo/data/trade/`, separated into BUY and SELL compositions.

Each row retains parent Book hash, lifecycle hash, Unix, snapshot Unix,
instrument, and side. All discovery datasets use `instrument/unix_date`
partitions. The three writers start concurrently after Book replay.

## Data environment

| Layer | Technology | Role |
|---|---|---|
| parsing/modeling | Python dataclasses, Decimal, enums | protocol-neutral typed records |
| batching | PyArrow | canonical schemas and bounded batches |
| persistence | Parquet with Hive partitions | Spark/Polars-compatible storage |
| validation/publication | Polars | parity checks and browser resource build |
| distributed transport | optional Spark `binaryFile` + `mapInArrow` | parallel binary source ingestion |
| frontend | Next.js/React | refreshable operations and trading views |
| deployment | OpenNext/Cloudflare through ChatGPT Sites | public static console |

Generated integration Parquet is Git-ignored. The browser consumes a small
manifest, paginated record pages, and one selected instrument replay file at
a time using `cache: no-store`.

## Run

```powershell
cd demo
python scripts/run_pipeline.py
```

The script validates messages, Books, live-order integrity, flat-event
parity, discovery uniqueness, and frontend publication.
