# Persisted schema reference

This is the physical data dictionary shown in the Presentation frontend.
Types and nullability match the canonical PyArrow schemas used to write
Parquet. Every timestamp is Unix nanoseconds and every `decimal128` has
precision 38 and scale 18.

## Message

Path: `demo/data/message/`  
Grain: one normalized protocol role emitted from a source line.  
Unique key: `(rtype, hash)`.  
Hive partitions: `cat/instrument/unix_date`.

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `hash` | `int64` | No | Unique hash for this typed observation. |
| `xhash` | `int64` | No | Stable hash shared by records in one lifecycle. |
| `unix` | `int64` | No | Official event time, primarily FIX tag 60. |
| `cunix` | `int64` | Yes | Source creation time, primarily FIX tag 52. |
| `punix` | `int64` | Yes | Previous lifecycle version time. |
| `eunix` | `int64` | Yes | Expiry or removal time. |
| `sunix` | `int64` | Yes | Represented event time for a generated snapshot. |
| `runix` | `int64` | No | Local recorder time. |
| `version` | `int64` | No | Monotonic lifecycle version, starting at zero. |
| `state` | `int64` | No | Normalized lifecycle `State` value. |
| `mic` | `int64` | No | Packed four-byte Market Identifier Code. |
| `symbol` | `string` | No | Generic source-facing record symbol. |
| `rtype` | `int64` | No | Normalized `RecordType` for routing and deduplication. |
| `fix_version` | `string` | Yes | FIX `BeginString`, such as `FIX.4.2` or `FIX.4.4`. |
| `sender_session_code` | `string` | Yes | FIX `SenderCompID`, tag 49. |
| `target_session_code` | `string` | Yes | FIX `TargetCompID`, tag 56. |
| `instrument_symbol` | `string` | Yes | Normalized traded instrument symbol. |
| `account_symbol` | `string` | Yes | Source account identifier. |
| `user_symbol` | `string` | Yes | Source user or trader identifier. |
| `side` | `int64` | Yes | Normalized `Side` enum value. |
| `tif` | `int64` | Yes | Normalized `TimeInForce` enum value. |
| `px` | `decimal128(38,18)` | Yes | Normalized price. |
| `ccy` | `int64` | Yes | Packed three-byte price currency. |
| `qty` | `decimal128(38,18)` | Yes | Normalized quantity. |
| `unit` | `string` | Yes | Quantity unit code. |
| `byte_size` | `int64` | No | Original source-line size used by bounded batching. |
| `fix_errors` | `map<int32,string>` | Yes | Tag-keyed parse errors; null when no error was produced. |
| `fix_tags` | `map<int32,list<string>>` | No | Complete repeated-tag FIX evidence. |

## Book

Path: `demo/data/book/`  
Grain: one changed or scheduled instrument state at one Unix.  
Unique key: `(instrument_symbol, unix)`.  
Hive partitions: `instrument/unix_date`.

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `hash` | `int64` | No | Unique hash for this persisted Book observation. |
| `xhash` | `int64` | No | Stable lifecycle hash for the instrument Book. |
| `unix` | `int64` | No | Book event or scheduled snapshot time. |
| `sunix` | `int64` | Yes | Last represented event time for a scheduled snapshot. |
| `instrument_symbol` | `string` | No | Instrument whose market state is represented. |
| `ccy` | `int64` | Yes | Last known Book price currency used as a side fallback. |
| `unit` | `string` | Yes | Last known Book quantity unit used as a side fallback. |
| `vwap` | `decimal128(38,18)` | Yes | Quantity-weighted price across all priced live Orders. |
| `last_exec_px` | `decimal128(38,18)` | Yes | One side's last Execution price or the mean of both defined sides. |
| `bid_count` | `int64` | No | Number of live bid Orders. |
| `bid_ccy` | `int64` | Yes | Last known bid-side price currency. |
| `bid_unit` | `string` | Yes | Last known bid-side quantity unit. |
| `bid_px` | `decimal128(38,18)` | Yes | Best live bid price. |
| `bid_qty` | `decimal128(38,18)` | Yes | Total live bid quantity. |
| `bid_vwap` | `decimal128(38,18)` | Yes | Quantity-weighted price of live bid Orders. |
| `bid_last_best_px` | `decimal128(38,18)` | Yes | Latest non-null best bid carried across Book events. |
| `bid_last_px` | `decimal128(38,18)` | Yes | Latest non-null bid Execution price carried forward. |
| `bid_last_ccy` | `int64` | Yes | Currency paired with the carried bid Execution price. |
| `bid_last_unit` | `string` | Yes | Quantity unit paired with the latest quantified bid Execution. |
| `ask_count` | `int64` | No | Number of live ask Orders. |
| `ask_ccy` | `int64` | Yes | Last known ask-side price currency. |
| `ask_unit` | `string` | Yes | Last known ask-side quantity unit. |
| `ask_px` | `decimal128(38,18)` | Yes | Best live ask price. |
| `ask_qty` | `decimal128(38,18)` | Yes | Total live ask quantity. |
| `ask_vwap` | `decimal128(38,18)` | Yes | Quantity-weighted price of live ask Orders. |
| `ask_last_best_px` | `decimal128(38,18)` | Yes | Latest non-null best ask carried across Book events. |
| `ask_last_px` | `decimal128(38,18)` | Yes | Latest non-null ask Execution price carried forward. |
| `ask_last_ccy` | `int64` | Yes | Currency paired with the carried ask Execution price. |
| `ask_last_unit` | `string` | Yes | Quantity unit paired with the latest quantified ask Execution. |
| `spread` | `decimal128(38,18)` | Yes | Signed current-or-last-known best ask minus bid; negative means bid exceeds ask. |
| `mid_px` | `decimal128(38,18)` | Yes | Midpoint of known side bests, or the sole known side price. |
| `imbalance` | `decimal128(38,18)` | Yes | Normalized bid-versus-ask live quantity imbalance. |
| `bid_limits` | `list<struct<OrderLimit>>` | No | Compact sorted bid depth for fast reads and display. |
| `ask_limits` | `list<struct<OrderLimit>>` | No | Compact sorted ask depth for fast reads and display. |
| `bid_live_orders` | `list<struct<Order>>` | No | Full latest live bid Order state. |
| `ask_live_orders` | `list<struct<Order>>` | No | Full latest live ask Order state. |
| `bid_order_events` | `list<struct<Order>>` | No | Bid Order events accepted exactly at this Book Unix. |
| `ask_order_events` | `list<struct<Order>>` | No | Ask Order events accepted exactly at this Book Unix. |
| `bid_execution_count` | `int64` | No | Number of bid Executions at this Book Unix. |
| `ask_execution_count` | `int64` | No | Number of ask Executions at this Book Unix. |
| `bid_executions` | `list<struct<Execution>>` | No | Bid Executions occurring exactly at this Book Unix. |
| `ask_executions` | `list<struct<Execution>>` | No | Ask Executions occurring exactly at this Book Unix. |

`OrderLimit` contains non-null `hash`, `xhash`, `unix`, and `indicative`,
plus nullable `px` and `qty`. Nested `Order` and `Execution` structs use the
same field contracts as the flattened tables below, excluding Book lineage.

## Flattened Order and Execution

Paths: `demo/data/order/` and `demo/data/execution/`.  
Grain: one Book-local event.  
Unique key: `(book_instrument_symbol, book_unix, book_side, hash)`.  
Hive partitions: `instrument/unix_date`.

Both tables start with the following Book lineage:

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `book_hash` | `int64` | No | Observation hash of the parent Book row. |
| `book_xhash` | `int64` | No | Stable lifecycle hash of the parent Book. |
| `book_unix` | `int64` | No | Parent Book event time. |
| `book_sunix` | `int64` | Yes | Represented event time when the parent is a snapshot. |
| `book_instrument_symbol` | `string` | No | Instrument copied from the parent Book. |
| `book_side` | `int64` | No | Side partition within the parent Book. |

Both tables then share these Record and Operation fields:

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `hash` | `int64` | No | Unique hash for this typed event. |
| `xhash` | `int64` | No | Stable lifecycle hash. |
| `unix` | `int64` | No | Official event time. |
| `cunix` | `int64` | Yes | Source creation time. |
| `punix` | `int64` | Yes | Previous lifecycle version time. |
| `eunix` | `int64` | Yes | Expiry or removal time. |
| `sunix` | `int64` | Yes | Represented snapshot time. |
| `runix` | `int64` | No | Recorder time. |
| `version` | `int64` | No | Monotonic lifecycle version. |
| `state` | `int64` | No | Normalized lifecycle `State`. |
| `mic` | `int64` | No | Packed Market Identifier Code. |
| `symbol` | `string` | No | Generic source-facing event symbol. |
| `sender_session_code` | `string` | Yes | FIX sender session identifier. |
| `target_session_code` | `string` | Yes | FIX target session identifier. |
| `instrument_symbol` | `string` | Yes | Normalized traded instrument. |
| `account_symbol` | `string` | Yes | Source account identifier. |
| `user_symbol` | `string` | Yes | Source user or trader identifier. |
| `side` | `int64` | Yes | Normalized market side. |
| `tif` | `int64` | Yes | Normalized time in force. |
| `px` | `decimal128(38,18)` | Yes | Event price. |
| `ccy` | `int64` | Yes | Packed price currency. |
| `qty` | `decimal128(38,18)` | Yes | Event quantity. |
| `unit` | `string` | Yes | Quantity unit code. |

Order adds:

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `order_id` | `string` | Yes | Primary normalized Order identifier. |
| `client_id` | `string` | Yes | Client Order identifier, typically FIX tag 11. |
| `venue_id` | `string` | Yes | Venue Order identifier, typically FIX tag 37. |
| `reject_reason` | `string` | Yes | Normalization or lifecycle rejection reason. |
| `indicative` | `bool` | No | Whether the Order is non-firm liquidity. |
| `hqty` | `decimal128(38,18)` | Yes | Inferred hidden quantity across lifecycle updates. |
| `execs` | `list<int64>` | No | Execution lifecycle hashes linked to the Order. |

Execution adds:

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `orders` | `list<int64>` | No | Order lifecycle hashes linked to the Execution. |

## Trade

Path: `demo/data/trade/`  
Grain: all Executions for one exact instrument and event Unix.  
Unique key: `(book_instrument_symbol, unix, hash)`.  
Hive partitions: `instrument/unix_date`.

| Field name | Physical type | Nullable | Business description |
|---|---|---:|---|
| `book_hash` | `int64` | No | Observation hash of the source Book. |
| `book_xhash` | `int64` | No | Stable lifecycle hash of the source Book. |
| `book_unix` | `int64` | No | Source Book event time. |
| `book_sunix` | `int64` | Yes | Represented time when the source Book is a snapshot. |
| `book_instrument_symbol` | `string` | No | Instrument copied from the source Book. |
| `hash` | `int64` | No | Unique hash of the exact-time Execution composition. |
| `xhash` | `int64` | No | Stable transaction-time composition hash. |
| `unix` | `int64` | No | Shared Execution event time. |
| `cunix` | `int64` | Yes | Earliest defined component creation time. |
| `runix` | `int64` | No | Trade materialization time. |
| `state` | `int64` | No | Coherent state of the component Executions. |
| `mic` | `int64` | No | Coherent packed Market Identifier Code. |
| `symbol` | `string` | No | Generic Trade record symbol. |
| `instrument_symbol` | `string` | Yes | Normalized traded instrument. |
| `side` | `int64` | Yes | Aggregate side when the flow is one-sided. |
| `px` | `decimal128(38,18)` | Yes | Quantity-weighted Execution price. |
| `ccy` | `int64` | Yes | Coherent packed price currency. |
| `qty` | `decimal128(38,18)` | Yes | Gross executed quantity. |
| `unit` | `string` | Yes | Coherent quantity unit. |
| `buy_qty` | `decimal128(38,18)` | Yes | Gross BUY Execution quantity. |
| `sell_qty` | `decimal128(38,18)` | Yes | Gross SELL Execution quantity. |
| `net_qty` | `decimal128(38,18)` | Yes | BUY quantity minus SELL quantity. |
| `buy_count` | `int64` | No | Number of BUY component Executions. |
| `sell_count` | `int64` | No | Number of SELL component Executions. |
| `buy_executions` | `list<struct<Execution>>` | No | Full BUY component Executions. |
| `sell_executions` | `list<struct<Execution>>` | No | Full SELL component Executions. |

## Partition columns

Partition columns are encoded by the Hive directory path rather than repeated
inside each Parquet payload.

| Dataset | Field name | Physical type | Nullable | Business description |
|---|---|---|---:|---|
| Message | `cat` | `string` | No | `market`, `referential`, or `unknown` routing category. |
| Message | `instrument` | `string` | No | Instrument route or the unknown sentinel. |
| All | `unix_date` | `string` | No | UTC calendar date derived from event Unix. |
| Book/Order/Execution/Trade | `instrument` | `string` | No | Instrument Hive partition used for pruning. |
