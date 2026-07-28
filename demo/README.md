# Saga market replay demo

The demo is the visible integration of the source-to-analytics workflow.

## Pages

- `/` — business objective, workflow, and validated dataset summary;
- `/ingestion` — ZIP/text upload, bundled sample replay, instrument workers,
  KPIs, paginated Messages, and parse-error details;
- `/trading` — UTC Book replay, live depth, local Order/Execution events,
  explicit price currency and quantity units, and market statistics;
- `/trades` — exact-Unix BUY/SELL Execution exchange analysis from the final
  Trade table;
- `/audit` — lifecycle filters and bounded detail modals backed by final Order
  and Execution tables;
- `/presentation` — a 60-minute evidence-led project narrative and live KPIs.

The Presentation schema dictionary exposes Message, Book, Order, Execution,
and Trade field names with physical types, nullability, and business
descriptions.

## Data flow

```mermaid
flowchart LR
    A[ZIP / text / custom Messages] --> B[MessageRecorder]
    B --> C[Instrument workers]
    C --> D[(data/message)]
    D --> E[BookRecorder]
    E --> F[(data/book)]
    F --> G[BookDiscoveryRecorder]
    G --> H[(data/order)]
    G --> I[(data/execution)]
    G --> T[(data/trade)]
    D --> J[Record pages]
    F --> K[Instrument replay files]
    T --> U[Trade analysis resource]
    J --> L[Ingestion]
    K --> M[Trading]
```

The Ingestion page visualizes each instrument as:

```text
Normalize -> Book -> Order
                  |-> Execution
                  \-> Trade
```

Order, Execution, and Trade materialization start concurrently as soon as
the instrument Book output is complete. Every node exposes status and row
count. The browser simulation pauses one second between dependency blocks so
the chain is visible; backend execution is not throttled. UTC values display
as `YYYY-MM-DD HH:mm:ss.SSS UTC`.

The header theme toggle switches the complete console between persisted dark
and light modes.

## Run

```powershell
cd ../python
python -m pip install -e ".[dev]"

cd ../demo
npm install
python scripts/run_pipeline.py
npm run dev
```

Open `http://localhost:3000`.

## Persisted outputs

| Path | Content |
|---|---|
| `data/message/` | normalized Message Parquet |
| `data/book/` | event and scheduled Book Parquet |
| `data/order/` | flat Book-local Order events |
| `data/execution/` | flat Book-local Executions |
| `data/trade/` | same-instrument, same-Unix Execution compositions |
| `public/data/manifest.json` | KPI and instrument catalog |
| `public/data/records/` | paginated record detail |
| `public/data/books/` | one replay resource per instrument |
| `public/data/trades/` | refreshable Trade analysis resource |

Matching partitions are replaced on rerun. Browser reads are refreshable and
use `cache: no-store`.

## Checked result

- 3,000 source rows;
- 3,478 persisted Messages with 100% `(rtype, hash)` uniqueness;
- 3,005 Books;
- 3,000 flattened Orders, 478 flattened Executions, and 478 Trades;
- seven independent instrument workers;
- 155 Python tests and a passing production build.

## Commands

| Command | Purpose |
|---|---|
| `python scripts/run_pipeline.py` | rebuild and validate all datasets |
| `npm run dev` | local frontend |
| `npm run typecheck` | TypeScript validation |
| `npm run build:cloudflare` | production OpenNext build |

See the root [README](../README.md) for the summary and
[docs](../docs/README.md) for focused references.
