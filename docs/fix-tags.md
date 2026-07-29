# Demo FIX tag inventory

This inventory is generated from the non-empty lines in
`demo/public/fix_logs.txt.zip`. The archive contains 3,000 source lines and
exactly 26 unique numeric FIX tags. It contains two message types:

- 1,000 `NewOrderSingle(35=D)` messages;
- 2,000 `ExecutionReport(35=8)` messages.

The same archive contains 1,413 `FIX.4.2` and 1,587 `FIX.4.4` source rows.
See the [version compatibility matrix](fix-versions.md) for per-version tag
counts and execution semantics.

Presence in this illustrative archive is observational; it does not imply
that every optional tag is valid for every message type or TT configuration.
Raw values remain in `Message.fix_tags` even when Saga does not model them.

## All unique tags

| Tag | FIX field | D rows | 8 rows | Total | Saga use |
|---:|---|---:|---:|---:|---|
| 1 | Account | 1,000 | 2,000 | 3,000 | `account_symbol`, lifecycle scope |
| 8 | BeginString | 1,000 | 2,000 | 3,000 | FIX version and session identity |
| 9 | BodyLength | 1,000 | 2,000 | 3,000 | retained raw |
| 10 | CheckSum | 1,000 | 2,000 | 3,000 | retained raw |
| 11 | ClOrdID | 1,000 | 2,000 | 3,000 | primary client order lifecycle ID |
| 15 | Currency | 1,000 | 2,000 | 3,000 | normalized price currency |
| 17 | ExecID | 0 | 2,000 | 2,000 | execution lifecycle ID |
| 21 | HandlInst | 231 | 0 | 231 | retained raw |
| 22 | IDSource / SecurityIDSource | 207 | 0 | 207 | instrument identity source |
| 34 | MsgSeqNum | 1,000 | 2,000 | 3,000 | retained source ordering evidence |
| 35 | MsgType | 1,000 | 2,000 | 3,000 | normalized `RecordType` |
| 37 | OrderID | 0 | 2,000 | 2,000 | TT/venue order identity fallback |
| 38 | OrderQty | 219 | 0 | 219 | total order quantity fallback |
| 39 | OrdStatus | 0 | 2,000 | 2,000 | normalized lifecycle `State` |
| 44 | Price | 200 | 0 | 200 | order limit price |
| 49 | SenderCompID | 1,000 | 2,000 | 3,000 | `sender_session_code` |
| 52 | SendingTime | 1,000 | 2,000 | 3,000 | creation Unix nanoseconds |
| 54 | Side | 1,000 | 2,000 | 3,000 | normalized buy/sell side |
| 55 | Symbol | 1,000 | 2,000 | 3,000 | symbol and instrument partition |
| 56 | TargetCompID | 1,000 | 2,000 | 3,000 | `target_session_code` |
| 59 | TimeInForce | 215 | 404 | 619 | normalized `TimeInForce` |
| 60 | TransactTime | 1,000 | 2,000 | 3,000 | primary event Unix nanoseconds |
| 100 | ExDestination | 196 | 422 | 618 | MIC normalization or parse error |
| 102 | CxlRejReason | 209 | 429 | 638 | retained raw quality evidence |
| 150 | ExecType | 0 | 2,000 | 2,000 | order-versus-execution classification |
| 526 | SecondaryClOrdID | 174 | 388 | 562 | client order ID fallback |

The demo quality profile reserves `ABC` as an intentionally invalid
`SenderCompID`. A source value of `49=ABC` is retained in
`sender_session_code` and `fix_tags`, while `fix_errors[49]` records
`ValueError: reserved demo SenderCompID placeholder: 'ABC'`. This is a
dataset-specific quality example, not a universal FIX restriction.

## Price and quantity evidence in this archive

The fixture has a deliberately sparse market projection:

| Evidence | Source rows | Unique order lifecycles |
|---|---:|---:|
| `Price(44)` | 200 | 200 |
| `OrderQty(38)` | 219 | 219 |
| Both price and quantity | 40 | 40 |
| Quantity but no price | 179 | 179 |
| Price but no quantity | 160 | 160 |
| Neither | 621 | 621 |

No source row contains tags 6, 14, 31, 32, 40, 99, 110, 132–135, 151,
270, 271, 637, 669, 687, 1088, 1138, 1364, 1365, or 16568. Saga supports
relevant values from those tags for real TT captures, but they cannot improve
this fixture because the evidence is absent.

## Authoritative pricing and quantity rules

TT documents `Price(44)` as the order price for limit and stop-limit orders
when `OrdType(40)` is 2 or 4. The fixture omits tag 40, so Saga accepts a
present tag 44 as explicit price evidence without inventing an order type.
During book conversion it retries retained tag 44 when the persisted typed
price is missing, then `with_previous()` carries the last known live price.

TT documents `OrderQty(38)` as total order quantity and
`LeavesQty(151)` as remaining working quantity. Saga uses:

1. `LeavesQty(151)`;
2. side-specific quote size or disclosed/refresh quantity;
3. `max(0, OrderQty(38) - CumQty(14))` when both operands exist;
4. `OrderQty(38)` as the new-order fallback.

Execution quantity remains newly filled quantity from `LastQty(32)` or fill
groups. `CumQty(14)` is never treated as a new fill.
During Book replay, a terminal fill linked by the Order lifecycle uses the
matched Order's working price in preference to `LastPx(31)`. The raw FIX tag
remains preserved on the source Message for audit.

These rules follow TT’s official
[New Order Single (D)](https://library.tradingtechnologies.com/tt-fix/order-routing/Msg_NewOrderSingle_D.html)
and
[Execution Report (8)](https://library.tradingtechnologies.com/tt-fix/tt-fix-order-routing/supported-application-messages/execution-report-8-message/)

### MIC defaults

- `BINANCE` is normalized to `BNCX`.
- `FOREX`, `FX`, generic OTC/spot-FX destinations, and explicit `XXXX`
  normalize to `XXXX`.
- A recognized six-letter ISO currency pair or FIX currency security type
  also defaults to `XXXX` when no venue is supplied.
- `XXXX` means generic OTC spot foreign exchange or another unlisted
  currency transaction; unrelated unsupported destinations remain
  `UNKNOWN` and retain a tag-specific parsing error.
documentation.

The 160 fixture rows carrying price without quantity are normalized to unit
live-order quantity after all FIX candidates are exhausted. More generally,
a priced execution receives quantity `1`, a priced live order receives `1`,
and a priced terminal order receives `0`. This is Saga's explicit
sparse-record policy; it is not inferred from FIX.

The
[OnixS FIX 4.4 dictionary](https://www.onixs.biz/fix-dictionary/4.4/fields_by_tag.html)
independently confirms the standard roles of `LastPx(31)`, `LastQty(32)`,
`OrderQty(38)`, `OrdStatus(39)`, `Price(44)`, `ExecType(150)`, and
`LeavesQty(151)`.

## Reproduce the inventory

The inventory can be checked without extracting the ZIP:

```python
from collections import Counter
from zipfile import ZipFile

counts = Counter()
with ZipFile("demo/public/fix_logs.txt.zip") as archive:
    for name in archive.namelist():
        if name.endswith("/"):
            continue
        for raw in archive.read(name).splitlines():
            payload = raw.decode("utf-8").partition(" : ")[2]
            for field in payload.split("|"):
                tag, separator, _ = field.partition("=")
                if separator:
                    counts[int(tag)] += 1

print(dict(sorted(counts.items())))
```
