export type SchemaField = {
  name: string;
  type: string;
  nullable: boolean;
  description: string;
};

export type DatasetSchema = {
  name: "Message" | "Book" | "Order" | "Execution" | "Trade";
  path: string;
  grain: string;
  key: string;
  partitions: string;
  fields: SchemaField[];
};

const field = (
  name: string,
  type: string,
  nullable: boolean,
  description: string,
): SchemaField => ({ name, type, nullable, description });

const bookLineage = [
  field("book_hash", "int64", false, "Observation hash of the parent Book row."),
  field("book_xhash", "int64", false, "Stable lifecycle hash of the parent Book."),
  field("book_unix", "int64", false, "Parent Book event time in Unix nanoseconds."),
  field("book_sunix", "int64", true, "Represented event time when the parent is a scheduled snapshot."),
  field("book_instrument_symbol", "string", false, "Instrument partition copied from the parent Book."),
];

const recordFields = [
  field("hash", "int64", false, "Unique hash for this typed observation."),
  field("xhash", "int64", false, "Stable hash shared by records in one lifecycle."),
  field("unix", "int64", false, "Official event time in Unix nanoseconds."),
  field("cunix", "int64", true, "Source creation time in Unix nanoseconds."),
  field("punix", "int64", true, "Previous lifecycle version time in Unix nanoseconds."),
  field("eunix", "int64", true, "Expiry or removal time in Unix nanoseconds."),
  field("sunix", "int64", true, "Represented event time for a generated snapshot."),
  field("runix", "int64", false, "Local recorder time in Unix nanoseconds."),
  field("version", "int64", false, "Monotonic lifecycle version, starting at zero."),
  field("state", "int64", false, "Normalized lifecycle State enum value."),
  field("mic", "int64", false, "Packed four-byte Market Identifier Code."),
  field("symbol", "string", false, "Generic source-facing record symbol."),
];

const operationFields = [
  field("sender_session_code", "string", true, "FIX SenderCompID from tag 49."),
  field("target_session_code", "string", true, "FIX TargetCompID from tag 56."),
  field("instrument_symbol", "string", true, "Normalized traded instrument symbol."),
  field("account_symbol", "string", true, "Source account identifier."),
  field("user_symbol", "string", true, "Source user or trader identifier."),
  field("side", "int64", true, "Normalized Side enum value."),
  field("tif", "int64", true, "Normalized TimeInForce enum value."),
  field("px", "decimal128(38,18)", true, "Normalized price."),
  field("ccy", "int64", true, "Packed three-byte price currency code."),
  field("qty", "decimal128(38,18)", true, "Normalized quantity."),
  field("unit", "string", true, "Quantity unit code."),
];

const orderFields = [
  ...recordFields,
  ...operationFields,
  field("order_id", "string", true, "Primary normalized Order identifier."),
  field("client_id", "string", true, "Client Order identifier, typically FIX tag 11."),
  field("venue_id", "string", true, "Venue Order identifier, typically FIX tag 37."),
  field("reject_reason", "string", true, "Explicit normalization or lifecycle rejection reason."),
  field("indicative", "bool", false, "True when the Order must not be treated as firm liquidity."),
  field("hqty", "decimal128(38,18)", true, "Inferred hidden quantity carried across lifecycle updates."),
  field("execs", "list<int64>", false, "Execution lifecycle hashes linked to this Order."),
];

const executionFields = [
  ...recordFields,
  ...operationFields,
  field("orders", "list<int64>", false, "Order lifecycle hashes linked to this Execution."),
];

export const DATASET_SCHEMAS: DatasetSchema[] = [
  {
    name: "Message",
    path: "data/message/",
    grain: "One normalized protocol role emitted from a source line.",
    key: "(rtype, hash)",
    partitions: "cat / instrument / unix_date",
    fields: [
      ...recordFields,
      field("rtype", "int64", false, "Normalized RecordType used for typed routing and deduplication."),
      field("fix_version", "string", true, "FIX BeginString version, such as FIX.4.2 or FIX.4.4."),
      ...operationFields,
      field("byte_size", "int64", false, "Original source-line size used for bounded batching KPIs."),
      field("fix_errors", "map<int32,string>", true, "Tag-keyed parse errors; null when parsing produced no errors."),
      field("fix_tags", "map<int32,list<string>>", false, "Complete repeated-tag FIX evidence retained from the source."),
    ],
  },
  {
    name: "Book",
    path: "data/book/",
    grain: "One changed or scheduled instrument state at one Unix.",
    key: "(instrument_symbol, unix)",
    partitions: "instrument / unix_date",
    fields: [
      field("hash", "int64", false, "Unique hash for this persisted Book observation."),
      field("xhash", "int64", false, "Stable lifecycle hash for the instrument Book."),
      field("unix", "int64", false, "Book event or scheduled snapshot time in Unix nanoseconds."),
      field("sunix", "int64", true, "Last represented event time for a scheduled snapshot."),
      field("instrument_symbol", "string", false, "Instrument whose market state is represented."),
      field("ccy", "int64", true, "Last known Book price currency, used as a side fallback."),
      field("unit", "string", true, "Last known Book quantity unit, used as a side fallback."),
      field("vwap", "decimal128(38,18)", true, "Quantity-weighted price across all priced live Orders."),
      field("last_exec_px", "decimal128(38,18)", true, "One side's last Execution price or the mean of both defined sides."),
      field("bid_count", "int64", false, "Number of live bid Orders."),
      field("bid_ccy", "int64", true, "Last known bid-side price currency."),
      field("bid_unit", "string", true, "Last known bid-side quantity unit."),
      field("bid_px", "decimal128(38,18)", true, "Best live bid price."),
      field("bid_qty", "decimal128(38,18)", true, "Total live bid quantity."),
      field("bid_vwap", "decimal128(38,18)", true, "Quantity-weighted price of live bid Orders."),
      field("bid_last_best_px", "decimal128(38,18)", true, "Latest non-null best bid carried across Book events."),
      field("bid_last_px", "decimal128(38,18)", true, "Latest non-null bid Execution price carried forward."),
      field("bid_last_ccy", "int64", true, "Currency paired with the carried bid Execution price."),
      field("bid_last_unit", "string", true, "Quantity unit paired with the latest quantified bid Execution."),
      field("ask_count", "int64", false, "Number of live ask Orders."),
      field("ask_ccy", "int64", true, "Last known ask-side price currency."),
      field("ask_unit", "string", true, "Last known ask-side quantity unit."),
      field("ask_px", "decimal128(38,18)", true, "Best live ask price."),
      field("ask_qty", "decimal128(38,18)", true, "Total live ask quantity."),
      field("ask_vwap", "decimal128(38,18)", true, "Quantity-weighted price of live ask Orders."),
      field("ask_last_best_px", "decimal128(38,18)", true, "Latest non-null best ask carried across Book events."),
      field("ask_last_px", "decimal128(38,18)", true, "Latest non-null ask Execution price carried forward."),
      field("ask_last_ccy", "int64", true, "Currency paired with the carried ask Execution price."),
      field("ask_last_unit", "string", true, "Quantity unit paired with the latest quantified ask Execution."),
      field("spread", "decimal128(38,18)", true, "Signed current-or-last-known best ask minus bid; negative means bid exceeds ask."),
      field("mid_px", "decimal128(38,18)", true, "Midpoint of known side bests, or the sole known side price."),
      field("imbalance", "decimal128(38,18)", true, "Normalized bid-versus-ask live quantity imbalance."),
      field("bid_limits", "list<struct<OrderLimit>>", false, "Compact sorted bid depth for fast reads and display."),
      field("ask_limits", "list<struct<OrderLimit>>", false, "Compact sorted ask depth for fast reads and display."),
      field("bid_live_orders", "list<struct<Order>>", false, "Full latest live bid Order state."),
      field("ask_live_orders", "list<struct<Order>>", false, "Full latest live ask Order state."),
      field("bid_order_events", "list<struct<Order>>", false, "Bid Order events accepted exactly at this Book Unix."),
      field("ask_order_events", "list<struct<Order>>", false, "Ask Order events accepted exactly at this Book Unix."),
      field("bid_execution_count", "int64", false, "Number of bid Executions at this Book Unix."),
      field("ask_execution_count", "int64", false, "Number of ask Executions at this Book Unix."),
      field("bid_executions", "list<struct<Execution>>", false, "Bid Executions occurring exactly at this Book Unix."),
      field("ask_executions", "list<struct<Execution>>", false, "Ask Executions occurring exactly at this Book Unix."),
    ],
  },
  {
    name: "Order",
    path: "data/order/",
    grain: "One Book-local normalized Order event.",
    key: "(book_instrument_symbol, book_unix, book_side, hash)",
    partitions: "instrument / unix_date",
    fields: [
      ...bookLineage,
      field("book_side", "int64", false, "Side partition within the parent Book."),
      ...orderFields,
    ],
  },
  {
    name: "Execution",
    path: "data/execution/",
    grain: "One Book-local normalized Execution.",
    key: "(book_instrument_symbol, book_unix, book_side, hash)",
    partitions: "instrument / unix_date",
    fields: [
      ...bookLineage,
      field("book_side", "int64", false, "Side partition within the parent Book."),
      ...executionFields,
    ],
  },
  {
    name: "Trade",
    path: "data/trade/",
    grain: "All Executions for one exact instrument and event Unix.",
    key: "(book_instrument_symbol, unix, hash)",
    partitions: "instrument / unix_date",
    fields: [
      ...bookLineage,
      field("hash", "int64", false, "Unique hash of this exact-time Execution composition."),
      field("xhash", "int64", false, "Stable transaction-time composition hash."),
      field("unix", "int64", false, "Shared Execution event time in Unix nanoseconds."),
      field("cunix", "int64", true, "Earliest defined component creation time."),
      field("runix", "int64", false, "Trade materialization time in Unix nanoseconds."),
      field("state", "int64", false, "Coherent normalized state of the component Executions."),
      field("mic", "int64", false, "Coherent packed Market Identifier Code."),
      field("symbol", "string", false, "Generic Trade record symbol."),
      field("instrument_symbol", "string", true, "Normalized traded instrument symbol."),
      field("side", "int64", true, "Aggregate side when the flow is one-sided."),
      field("px", "decimal128(38,18)", true, "Quantity-weighted Execution price."),
      field("ccy", "int64", true, "Coherent packed price currency."),
      field("qty", "decimal128(38,18)", true, "Gross executed quantity."),
      field("unit", "string", true, "Coherent quantity unit."),
      field("buy_qty", "decimal128(38,18)", true, "Gross BUY Execution quantity."),
      field("sell_qty", "decimal128(38,18)", true, "Gross SELL Execution quantity."),
      field("net_qty", "decimal128(38,18)", true, "BUY quantity minus SELL quantity."),
      field("buy_count", "int64", false, "Number of BUY component Executions."),
      field("sell_count", "int64", false, "Number of SELL component Executions."),
      field("buy_executions", "list<struct<Execution>>", false, "Full BUY component Executions."),
      field("sell_executions", "list<struct<Execution>>", false, "Full SELL component Executions."),
    ],
  },
];
