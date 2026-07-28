# Saga

Saga turns captured FIX traffic into auditable Messages, deterministic
order-book snapshots, and flat Order, Execution, and Trade tables. The repository
contains the Python data pipeline, tests, documentation, and a refreshable
Next.js operations console.

**Live website:** [https://saga-market-replay.nifill.chatgpt.site/](https://saga-market-replay.nifill.chatgpt.site/)

## Business understanding

Trading captures are valuable only when each observation is traceable, time
semantics are explicit, and reconstructed liquidity does not retain stale
orders. Saga answers:

1. What did the source send?
2. How was it normalized?
3. Was it persisted once without losing raw FIX evidence?
4. What did each instrument book contain at any UTC instant?
5. Can analysts query Orders, Executions, and transaction-time Trades without
   unpacking nested Books?

Key decisions:

- `hash` identifies one observation within a `RecordType`; deduplication uses
  `(rtype, hash)`.
- `xhash` identifies a lifecycle across versions.
- timestamps are Unix nanoseconds and display as explicit UTC datetimes.
- repeated FIX tags and tag-level parse errors are retained.
- only the latest non-terminal Order version contributes to live depth.
- scheduled Books repeat live state but never repeat timestamp-local events.
- flat Order, Execution, and Trade datasets are derived by reading Book
  Parquet back.

## Data acquisition

### Data sources

`MessageRecorder` auto-detects ZIP archives and plain text logs from paths or
in-memory contents. Custom `Message` lists can be staged with `add_messages()`;
`randomize_messages()` generates deterministic records for fast testing.
Every source shares the same filtering, sorting, deduplication, batching, and
Parquet flush. The tracked capture is `demo/public/fix_logs.txt.zip`.

The current parser supports the observed FIX 4.2 and FIX 4.4 fields, TT
execution-report semantics, repeated tags, session routing, identifiers,
side, state, price, quantity, currency, and time-in-force.

### Pipeline

```mermaid
flowchart LR
    A[ZIP / text / custom Messages] --> B[Detect and stream source]
    B --> C[Parse Messages]
    C --> D[Route by instrument]

    subgraph P[Parallel worker per instrument]
      D --> E[Normalize and deduplicate]
      E --> F[(Message Parquet)]
      F --> G[Replay live lifecycle]
      G --> H[(Book Parquet)]
      H --> I[Order materialization]
      H --> J[Execution materialization]
      H --> T[Trade composition]
    end

    I --> K[(Order Parquet)]
    J --> L[(Execution Parquet)]
    T --> U[(Trade Parquet)]
    F --> M[Record index and pages]
    H --> N[Instrument replay resources]
    M --> O[Ingestion console]
    N --> Q[Trading console]
```

Run the visible end-to-end workflow:

```powershell
python demo/scripts/run_pipeline.py
```

### Data environment

| Location | Purpose |
|---|---|
| `python/src/saga/` | models, FIX parsing, Arrow/Parquet recorders |
| `python/tests/` | mirrored unit tests |
| `demo/data/message/` | partitioned normalized Messages |
| `demo/data/book/` | partitioned Book snapshots |
| `demo/data/order/` | flattened timestamp-local Order events |
| `demo/data/execution/` | flattened Execution events |
| `demo/data/trade/` | same-instrument, same-Unix execution groups |
| `demo/public/data/` | bounded browser manifest, pages, and replay files |
| `demo/` | Overview, Ingestion, Trading, Trades, Audit, and Presentation frontend |
| `docs/` | presentation-focused technical references |

Generated `demo/data/` files are Git-ignored. Browser resources are
regenerated and persisted for the demo.

## Data modelization

### Core hierarchy

```mermaid
classDiagram
    Record <|-- Message
    Record <|-- Operation
    Operation <|-- Order
    Operation <|-- Execution
    Operation <|-- Trade
    Operation <|-- BookSide
    Operation <|-- Book
    Book *-- BookSide
    BookSide o-- Order
    BookSide o-- Execution
    Record <|-- Referential
    Referential <|-- Account
    Referential <|-- Security
    Referential <|-- Instrument
```

### Table structure

| Dataset | Grain | Important fields | Partitions |
|---|---|---|---|
| Message | one normalized source role | hashes, UTC nanos, type/state/side, typed fields, FIX tags/errors | `cat/instrument/unix_date` |
| Book | one changed or scheduled instrument state | bid/ask and global VWAP, last-Execution mean, limits, live Orders, local events | `instrument/unix_date` |
| Order | one local Order event exploded from a Book | complete Order plus parent Book provenance | `instrument/unix_date` |
| Execution | one local Execution exploded from a Book | complete Execution plus parent Book provenance | `instrument/unix_date` |
| Trade | one instrument and transaction Unix | BUY/SELL Execution compositions, VWAP, signed quantity, Book provenance | `instrument/unix_date` |

Prices and quantities use `Decimal(38,18)` in Parquet. Hashes and timestamps
are signed int64. Encoded enums use compact integer representations.

## KPIs for ingestion and process quality

| Control | Definition |
|---|---|
| source completeness | accepted non-empty rows and bytes |
| persisted uniqueness | distinct `(rtype, hash)` / persisted Messages |
| parse success | Messages without structured tag errors / Messages |
| partition coverage | instrument/date partitions produced |
| replay integrity | unique `(instrument, unix)` Books and no stale final Orders |
| event parity | flat rows equal nested Book event counts |
| trade parity | composed Trade executions equal flattened Executions |
| lifecycle quality | cancellations, fills, rejections, and live-order bounds |

### Validated demonstration

| KPI | Result |
|---|---:|
| Source rows / bytes | 3,000 / 662,065 |
| Persisted Messages | 3,478 |
| Hash uniqueness | 100.00% |
| Parse success | 83.18% |
| Orders / Executions | 3,000 / 478 |
| Cancelled / filled states | 522 / 956 |
| Book-rejected Orders with reasons | 621 |
| Instruments / Message partitions | 7 / 7 |
| Event / scheduled Books | 3,000 / 5 |
| Total Books | 3,005 |
| Flat Order / Execution rows | 3,000 / 478 |
| Transaction-time Trade rows | 478 |
| Order / Execution partitions | 7 / 7 |
| Maximum live Orders / final live Orders | 5 / 0 |
| Python tests | 155 passed |

## Frontend

The public console uses a dense dark market-terminal visual system:

- Overview summarizes the workflow and validated dataset.
- Ingestion shows the explicit archive-to-table graph, parallel instrument
  workers, quality KPIs, paginated records, and error-reason modals.
- Trading loads one instrument from disk, replays UTC Book states, and shows
  depth, local Order/Execution events, explicit currency/quantity units, and
  market-quality statistics.
- Trades compares BUY and SELL executions grouped at exact instrument Unix,
  with Book and Order provenance.
- Audit reads indexes and bounded pages generated from the final flattened
  Order and Execution Parquet tables, with lifecycle linkage and row modals.
- Presentation provides a 60-minute evidence-led narrative covering business
  understanding, acquisition, infrastructure, modelization, KPIs, controls,
  assumptions, and trade-offs.

Persisted requests use `cache: no-store`; full datasets are never cached in
the browser.

## Commands

```powershell
cd python
python -m pip install -e ".[dev]"
python -m pytest

cd ../demo
npm install
python scripts/run_pipeline.py
npm run typecheck
npm run build:cloudflare
```

## Documentation

- [Documentation map](docs/README.md)
- [Business understanding](docs/business-understanding.md)
- [Data acquisition](docs/data-acquisition.md)
- [Data model](docs/data-model.md)
- [Book replay](docs/book-analytics.md)
- [Ingestion KPIs](docs/ingestion-kpis.md)
- [Order and Execution audit](docs/order-execution-audit.md)
- [Trade analysis](docs/trade-analysis.md)
- [60-minute presentation guide](docs/presentation-guide.md)
- [Lineage, schemas, and demo filesystem](docs/lineage-and-filesystem.md)
- [Persisted schema field reference](docs/schema-reference.md)
- [FIX tag inventory](docs/fix-tags.md)
- [FIX 4.2/4.4 decisions](docs/fix-versions.md)
