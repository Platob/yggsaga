# Saga contributor instructions

## Project layout

- Python package: `python/src/saga/`
- Python tests: `python/tests/`, mirroring source paths
- Frontend/integration: `demo/`
- Focused documentation: `docs/`
- Generated integration Parquet: `demo/data/` (Git-ignored)
- Browser resources: `demo/public/data/`

Keep Python work isolated under `python/`. Keep one test module for each
source module; add cases to the matching file.

## General conventions

- Python 3.12+ typing and dataclasses are required.
- Use `TRecord`, not `RecordT`, for type variables.
- Numeric identifiers end in `_id`; string identifiers use `_code` or the
  domain-specific `_symbol`.
- Hashes and Unix timestamps are signed int64-compatible integers.
- Prices and quantities use `Decimal`.
- Do not add `ClassVar` merely to work around dataclass inheritance.
- Preserve user changes and do not restore explicitly removed abstractions.

Parser/classmethod pattern:

```python
@classmethod
def from_value(cls, value: object, default: object = ...) -> Self:
    try:
        ...
    except (TypeError, ValueError):
        if default is ...:
            raise
        return default
```

Generic `from_()` dispatches to the known typed parser. Ellipsis means
"raise"; an explicit fallback is returned on failure.

## Enums

- Protocol enums live in `saga/enums/`.
- Fixed-width codes use deterministic big-endian UTF-8 integer encoding.
- MIC, Side, and four-byte enums validate through their `from_*` parser.
- Currency uses a three-byte packed representation.
- Every enum has an explicit `UNKNOWN` sentinel.
- `MIC.merge_with()` and `State.merge_with()` prefer coherent known values.
- State values follow lifecycle order; terminal states include filled,
  closed, cancelled, rejected, expired, and deleted.

## Record and time semantics

`Record` is the shared dataclass. Important fields:

- `hash`: observation identity within a `RecordType`;
- `xhash`: stable lifecycle identity;
- `unix`: event/source time;
- `cunix`, `punix`, `eunix`, `sunix`, `runix`: creation, previous, expiry,
  represented snapshot, and recorder times;
- `version`, `state`, `mic`, `symbol`.

Rules:

- deduplicate persisted Messages by `(rtype, hash)`;
- `replace()` does not increment version;
- `with_previous()` increments a changed lifecycle and returns `None` for a
  no-op;
- merge operations keep the earliest defined Unix;
- `to_snapshot()` returns `None` at the same Unix and otherwise stores the
  represented time in `sunix`;
- frontend timestamps always render as
  `YYYY-MM-DD HH:mm:ss.SSS UTC`, never locale-dependent text.

## FIX Message parsing

`Message` retains `fix_tags: dict[int, list[str]]` and nullable
`fix_errors`. Never destructively pop raw evidence.

Observed rules:

- tag 60 is event time; tag 52 is creation time;
- tags 49 and 56 retain sender/target direction;
- demo captures treat `49=ABC` as a reserved placeholder quality error while
  retaining the original session value and FIX evidence;
- tag 44 is the primary Order price;
- tag 151 is remaining Order quantity;
- fallback remaining quantity is non-negative `38 - 14`;
- Execution price/quantity prefer tags 31/32, then supported TT fill groups;
- cumulative tag 14 is never a new fill quantity;
- terminal Order missing quantity becomes `0`, even without price;
- priced live Order and Execution missing quantity become `1`;
- unsupported typed values record tag-specific errors and keep raw tags.

An execution source emits distinct Order and Execution Message roles. Split
two-sided events into independent BUY and SELL roles with stable hashes.

## Typed market models

`Operation` carries session, instrument/account/user references, side, TIF,
price, currency, quantity, and unit.

`Order` adds order/client/venue IDs, rejection reason, indicative flag,
hidden quantity, and Execution links.

- unknown quantity zero -> `CANCELLED`;
- unknown positive quantity -> `CREATED`;
- repeated `CREATED` update -> `ACTIVE`;
- after inheritance, missing price, quantity, and state -> `REJECTED`;
- terminal/rejected/zero Orders are not alive.

`Execution` is timestamp-local and does not use `with_previous()`.

## Book replay

`BookSide.orders` and `.executions` contain events accepted at the current
Book Unix. `BookSide.alive` contains one latest live Order per `xhash`,
sorted by side-aware price, descending quantity, Unix, and hash.

At a new timestamp:

1. carry only `alive`;
2. clear local event lists;
3. apply Orders using `with_previous()`;
4. apply Executions without previous-Execution merging;
5. retain each side's latest non-null Execution price/currency and latest
   quantified Execution unit, using them to complete sparse Orders;
6. retain each side's latest non-null best price independently and use it
   when that side has no current live best;
7. synthesize linked Order consumption only when remaining quantity is not
   authoritative;
8. update side KPIs incrementally.

Persist best price, count, total quantity, side VWAP, cross-side Book VWAP,
last-known side bests, side-last Execution prices, currencies, and units, their
Book-level mean, spread, reference price, imbalance, compact `OrderLimit`s,
full live Orders, and full local Order/Execution events. The Book reference
price is the midpoint of current-or-last-known side bests, or the sole known
side price. Spread is signed `effective ask - effective bid`: negative means
the bid exceeds the ask, zero is locked, and positive is a normal ask-above-
bid market. A filled Execution linked to a known Order uses that Order's
working price even when the FIX fill carries a different price. Frontend
labels use “Last exec”, not “Last trade”.

Scheduled snapshots are epoch-aligned, default to one hour, require live
Orders, keep `sunix`, and contain no local events.

## Recorders and storage

`MessageRecorder`:

- auto-detects ZIP or plain text paths/contents;
- accepts custom `Message` lists and deterministic randomized Messages;
- respects independent row and byte batch limits;
- writes `cat/instrument/unix_date` Parquet;
- sorts deterministically and replaces matching partitions.

`BookRecorder`:

- scans only selected market instrument/date paths;
- applies a half-open Unix interval;
- replays each instrument independently;
- writes `instrument/unix_date` Book Parquet.

`BookDiscoveryRecorder`:

- reads persisted Book Parquet, not Messages;
- explodes only Book-local Order and Execution lists;
- adds parent Book hash, lifecycle hash, Unix, snapshot Unix, instrument,
  and side;
- writes distinct `order/`, `execution/`, and `trade/` datasets partitioned
  by instrument/date, starting all three writers in parallel;
- requires flat totals to equal nested list totals;
- requires unique `(instrument, book_unix, book_side, hash)` keys.

`Trade` groups all Executions sharing exact instrument/event Unix. It retains
BUY and SELL component lists and derives VWAP, gross/signed quantity,
currency, and unit. Do not widen the time window to force economic matches.

Spark is an optional transport in `saga/recorder/spark.py`; it uses
`binaryFile` and `mapInArrow` without duplicating parsing logic.

## Frontend

Routes are Overview, Ingestion, Trading, Trades, Audit, and Presentation.

- Persisted requests are refreshable and bounded (`cache: no-store`).
- The interactive Ingestion simulation pauses one second between dependency
  blocks for visibility; do not add this delay to backend recorders.
- Ingestion shows the archive graph, per-instrument
  `Normalize -> Book -> Order/Execution` worker graph, quality KPIs,
  paginated records, and explicit error-reason modals.
- Trading loads only one instrument and distinguishes empty, one-sided,
  two-sided, and crossed Books; show local Orders/Executions with currency and
  quantity units.
- Trading provides BBO and Book-reference OHLC candlestick replay. Standard
  candles are green for increases and red for decreases; Asian mode swaps the
  two meanings without changing bid/ask semantics elsewhere.
- Rejected Book Order events retain an explicit `reject_reason`; surface it
  prominently in Book-side and flattened Order modals when defined.
- Trades reads the final Trade resource and audits exact-Unix BUY/SELL flows.
- Presentation maps live results to business understanding, acquisition,
  infrastructure, modelization, KPIs, assumptions, controls, and trade-offs.
- Presentation schema tables list every persisted field name, exact physical
  type, nullability, and business description; keep them aligned with the
  PyArrow schemas and `docs/schema-reference.md`.
- Audit loads a lightweight final-table index and fetches bounded flattened
  Order or Execution detail pages on demand.
- Use black surfaces, white primary data, red actions/asks/errors, green
  bids/success, compact monospaced data, and minimal corner radii.
- Do not reintroduce a light or purple default theme.
- Dark is the default; the global header toggle persists an accessible light
  theme through the `data-theme` root attribute.

## Validation

Run:

```powershell
cd python
python -m pytest

cd ../demo
python scripts/run_pipeline.py
npm run typecheck
npm run build:cloudflare
```

Integration checks must cover:

- Message `(rtype, hash)` uniqueness;
- normalized fixture counts;
- unique `(instrument, unix)` Books;
- no scheduled events;
- one live Order per lifecycle and no stale final Orders;
- Order/Execution flattening parity and uniqueness;
- Trade composition parity and `(instrument, unix, hash)` uniqueness;
- manifest/browser row agreement.

Do not put large integration fixtures in unit tests. Use the tracked ZIP and
`demo/scripts/run_pipeline.py`.
