# FIX 4.2 and FIX 4.4 compatibility

Saga reads `BeginString(8)` into `Message.fix_version` and applies
version-specific `ExecutionReport(35=8)` classification. The bundled TT
archive contains:

| Version | Source rows | Execution-report convention |
|---|---:|---|
| `FIX.4.2` | 1,413 | `ExecType(150)=1/2` means partial/full fill |
| `FIX.4.4` | 1,587 | `ExecType(150)=F` means trade; `G/H` mean correction/cancel |

When tag 150 is absent, both versions retain the conservative fallback:
`OrdStatus(39)=1/2`, `LastPx(31)`, or `LastQty/LastShares(32)` can identify
an execution. An explicit tag 150 is interpreted according to its declared
FIX version. Unknown BeginString values are retained and recorded as tag 8
parse errors.

## All observed tags by version

Every tag in the fixture is retained in `fix_tags`. Counts below are source
rows containing the tag, before execution-to-order normalization.

| Tag | Standard field | FIX 4.2 | FIX 4.4 | Compatibility rule |
|---:|---|---:|---:|---|
| 1 | Account | 1,413 | 1,587 | same account identifier |
| 8 | BeginString | 1,413 | 1,587 | persisted as `fix_version` |
| 9 | BodyLength | 1,413 | 1,587 | retained transport evidence |
| 10 | CheckSum | 1,413 | 1,587 | retained transport evidence |
| 11 | ClOrdID | 1,413 | 1,587 | primary client order identity |
| 15 | Currency | 1,413 | 1,587 | same ISO currency role |
| 17 | ExecID | 942 | 1,058 | execution lifecycle identity |
| 21 | HandlInst | 113 | 118 | retained; value `1` in fixture |
| 22 | IDSource / SecurityIDSource | 88 | 119 | name changed; numeric identity and meaning retained |
| 34 | MsgSeqNum | 1,413 | 1,587 | source sequence evidence |
| 35 | MsgType | 1,413 | 1,587 | same session/order/report values used here |
| 37 | OrderID | 942 | 1,058 | venue/sell-side order identity fallback |
| 38 | OrderQty | 107 | 112 | total order quantity |
| 39 | OrdStatus | 942 | 1,058 | current lifecycle state |
| 44 | Price | 97 | 103 | explicit order price evidence |
| 49 | SenderCompID | 1,413 | 1,587 | source session sender |
| 52 | SendingTime | 1,413 | 1,587 | creation/source-send time |
| 54 | Side | 1,413 | 1,587 | values `1/2` normalize to buy/sell |
| 55 | Symbol | 1,413 | 1,587 | symbol/instrument fallback |
| 56 | TargetCompID | 1,413 | 1,587 | source session target |
| 59 | TimeInForce | 301 | 318 | observed `0/1/3` are common to both |
| 60 | TransactTime | 1,413 | 1,587 | primary official event time |
| 100 | ExDestination | 290 | 328 | venue/MIC candidate |
| 102 | CxlRejReason | 322 | 316 | standard type is integer; fixture `Y/N` values stay raw |
| 150 | ExecType | 942 | 1,058 | version-specific execution classification |
| 526 | SecondaryClOrdID | 268 | 294 | standard from FIX 4.3; accepted as a TT backport in 4.2 |

## Price and quantity rules shared by both versions

- `Price(44)` is the typed order price. When a projected Message has no
  typed price, book replay retries retained tag 44 before lifecycle
  carry-forward.
- `OrderQty(38)` is total quantity. `LeavesQty(151)` is preferred for live
  remaining quantity; otherwise Saga derives non-negative `38 - CumQty(14)`
  when both values are available.
- Execution price and new-fill quantity prefer `LastPx(31)` and tag 32.
- Venue aliases are version-independent: `BINANCE` maps to `BNCX`, while
  generic FX/OTC currency activity maps to `XXXX`.
  FIX 4.2 calls tag 32 `LastShares`; FIX 4.4 calls it `LastQty`, but its
  event-level meaning is unchanged.
- `AvgPx(6)` and `CumQty(14)` are lifecycle-cumulative values. They are
  never interpreted as a new execution quantity.
- Once these source candidates are exhausted, a priced execution defaults to
  quantity `1`; a priced order defaults to `1` while live and `0` when its
  normalized state is terminal. This is Saga's sparse-data normalization,
  not a FIX 4.2 or FIX 4.4 field rule. Unpriced records remain nullable.

## Source-specific deviations

The parser separates protocol compatibility from source conformance:

- tag 526 on a FIX 4.2 row is accepted because TT supplied it as a
  backward-compatible extension and it improves client identity;
- non-standard `CxlRejReason(102)=Y/N` values are preserved in `fix_tags`
  but are not projected into typed state;
- version knowledge never fabricates price or identifiers; the documented
  priced-record unit quantity fallback is version-independent.

## Primary specifications

- [FIX 4.2 field dictionary](https://fiximate.fixtrading.org/legacy/en/FIX.4.2/fields_sorted_by_tagnum.html)
- [FIX 4.2 Execution Report](https://fiximate.fixtrading.org/legacy/en/FIX.4.2/body_5756.html)
- [FIX 4.4 field dictionary](https://fiximate.fixtrading.org/legacy/en/FIX.4.4/fields_sorted_by_tagnum.html)
- [OnixS FIX 4.4 fields by tag](https://www.onixs.biz/fix-dictionary/4.4/fields_by_tag.html)
- [FIX Trading Community order-state semantics](https://www.fixtrading.org/online-specification/order-state-changes/)
