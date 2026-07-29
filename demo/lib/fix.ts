import JSZip from "jszip";
import type {
  BookExecution,
  BookLevel,
  BookOrder,
  BookSnapshot,
  DemoDataset,
  InstrumentPipelineTask,
  PipelineStage,
  RecordError,
} from "@/lib/types";
import {
  instrumentQuantityUnit,
  instrumentQuoteCurrency,
} from "@/lib/utils";

type Tags = Map<number, string[]>;

type ParsedMessage = {
  hash: string;
  unixMs: number;
  unix: string;
  recordedMs: number;
  creationMs: number | null;
  previousUnix: string | null;
  version: number;
  fixVersion: string | null;
  instrument: string | null;
  rtype: "ORDER" | "EXECUTION" | "OTHER";
  lifecycle: string;
  orderLifecycle: string | null;
  state: string;
  side: "BUY" | "SELL" | "BOTH" | null;
  px: number | null;
  qty: number | null;
  mic: string;
  senderSession: string | null;
  targetSession: string | null;
  account: string | null;
  user: string | null;
  tif: string | null;
  ccy: string | null;
  unit: string | null;
  orderId: string | null;
  clientId: string | null;
  venueId: string | null;
  rejectReason: string | null;
  tagCount: number;
  alive: boolean;
  indicative: boolean;
  byteSize: number;
  pairedExecutionHash: string | null;
  errors: RecordError[];
};

type Progress = {
  progress: number;
  stages: PipelineStage[];
  message: string;
};

const PIPELINE_STEP_DELAY_MS = 1_000;

function pipelineStepDelay() {
  return new Promise<void>((resolve) => {
    window.setTimeout(resolve, PIPELINE_STEP_DELAY_MS);
  });
}

const terminalStates = new Set([
  "FILLED",
  "CLOSED",
  "CANCELLED",
  "REJECTED",
  "EXPIRED",
]);

function isTerminalState(state: string): boolean {
  return terminalStates.has(state);
}

const initialStages: PipelineStage[] = [
  {
    id: "unpack",
    label: "Unpack archive",
    detail: "Discovering capture members",
    status: "waiting",
  },
  {
    id: "parse",
    label: "Parse messages",
    detail: "Persisting rtype and repeated FIX tags",
    status: "waiting",
  },
  {
    id: "normalize",
    label: "Normalize records",
    detail: "Parallel record-type/hash normalization by instrument",
    status: "waiting",
  },
  {
    id: "books",
    label: "Generate books",
    detail: "Parallel instrument replay with depth KPIs",
    status: "waiting",
  },
  {
    id: "orders",
    label: "Discover orders",
    detail: "Explode persisted Book order events",
    status: "waiting",
  },
  {
    id: "executions",
    label: "Discover executions",
    detail: "Explode persisted Book execution events",
    status: "waiting",
  },
  {
    id: "trades",
    label: "Compose trades",
    detail: "Group same-Unix buy and sell executions",
    status: "waiting",
  },
];

function stageState(
  active: PipelineStage["id"],
  done: PipelineStage["id"][] = [],
  tasks: InstrumentPipelineTask[] = [],
): PipelineStage[] {
  return initialStages.map((stage) => ({
    ...stage,
    tasks: stage.id === "normalize" ? tasks : undefined,
    status: done.includes(stage.id)
      ? "done"
      : stage.id === active
        ? "active"
        : "waiting",
  }));
}

function parseTimestamp(value: string): number {
  const match = value.match(
    /^(\d{4})(?:-?)(\d{2})(?:-?)(\d{2})[- T](\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?/,
  );
  if (!match) return Number.NaN;
  const [, year, month, day, hour, minute, second, fraction = ""] =
    match;
  const milliseconds = Number((fraction + "000").slice(0, 3));
  return Date.UTC(
    Number(year),
    Number(month) - 1,
    Number(day),
    Number(hour),
    Number(minute),
    Number(second),
    milliseconds,
  );
}

function tag(tags: Tags, ...ids: number[]): string | null {
  for (const id of ids) {
    const values = tags.get(id);
    if (values?.length) return values.at(-1) ?? null;
  }
  return null;
}

function decimalTag(tags: Tags, ...ids: number[]): number | null {
  for (const id of ids) {
    const value = tag(tags, id);
    if (value === null) continue;
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function weightedGroup(
  tags: Tags,
  pxTag: number,
  qtyTag: number,
): { px: number | null; qty: number | null } {
  const prices = tags.get(pxTag) ?? [];
  const quantities = tags.get(qtyTag) ?? [];
  if (!prices.length || prices.length !== quantities.length) {
    return { px: null, qty: null };
  }
  const pairs = prices.map((price, index) => ({
    px: Number(price),
    qty: Number(quantities[index]),
  }));
  if (
    pairs.some(
      (pair) =>
        !Number.isFinite(pair.px) ||
        !Number.isFinite(pair.qty),
    )
  ) {
    return { px: null, qty: null };
  }
  const qty = pairs.reduce((total, pair) => total + pair.qty, 0);
  return {
    px:
      qty > 0
        ? pairs.reduce(
            (total, pair) => total + pair.px * pair.qty,
            0,
          ) / qty
        : null,
    qty,
  };
}

function remainingQuantity(tags: Tags): number | null {
  const leaves = decimalTag(tags, 151);
  if (leaves !== null) return leaves;
  const order = decimalTag(tags, 38);
  const cumulative = decimalTag(tags, 14);
  return order === null || cumulative === null
    ? null
    : Math.max(0, order - cumulative);
}

function operationValues(
  tags: Tags,
  rtype: ParsedMessage["rtype"],
  side: ParsedMessage["side"],
): { px: number | null; qty: number | null } {
  if (rtype === "EXECUTION") {
    const fills = weightedGroup(tags, 1364, 1365);
    const legs = weightedGroup(tags, 637, 687);
    const average = decimalTag(tags, 6);
    return {
      px:
        decimalTag(tags, 31) ??
        fills.px ??
        legs.px ??
        decimalTag(tags, 669, 16568) ??
        (average !== null && average > 0 ? average : null) ??
        decimalTag(tags, 44, 99),
      qty:
        decimalTag(tags, 32) ??
        fills.qty ??
        legs.qty,
    };
  }
  const quotePx =
    side === "BUY"
      ? decimalTag(tags, 132)
      : side === "SELL"
        ? decimalTag(tags, 133)
        : null;
  const quoteQty =
    side === "BUY"
      ? decimalTag(tags, 134)
      : side === "SELL"
        ? decimalTag(tags, 135)
        : null;
  const average = decimalTag(tags, 6);
  return {
    px:
      decimalTag(tags, 44) ??
      quotePx ??
      decimalTag(tags, 99) ??
      (average !== null && average > 0 ? average : null),
    qty:
      decimalTag(tags, 151) ??
      quoteQty ??
      decimalTag(tags, 1138, 1088) ??
      remainingQuantity(tags) ??
      decimalTag(tags, 38),
  };
}

function timeInForce(value: string | null): string | null {
  return (
    ({
      "0": "DAY",
      "1": "GOOD_TILL_CANCEL",
      "2": "AT_THE_OPENING",
      "3": "IMMEDIATE_OR_CANCEL",
      "4": "FILL_OR_KILL",
      "5": "GOOD_TILL_CROSSING",
      "6": "GOOD_TILL_DATE",
      "7": "AT_THE_CLOSE",
    } as Record<string, string>)[value ?? ""] ?? null
  );
}

function parseTags(payload: string): Tags {
  const tags: Tags = new Map();
  for (const field of payload.split("|")) {
    if (!field) continue;
    const split = field.indexOf("=");
    if (split < 1) continue;
    const id = Number(field.slice(0, split));
    if (!Number.isInteger(id)) continue;
    const value = field.slice(split + 1);
    const values = tags.get(id) ?? [];
    values.push(value);
    tags.set(id, values);
  }
  return tags;
}

function stableHash(text: string): string {
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

function toNanos(milliseconds: number): string {
  return (BigInt(Math.trunc(milliseconds)) * 1_000_000n).toString();
}

function parseLine(line: string): ParsedMessage[] | null {
  const separator = line.indexOf(" : ");
  const payload = separator >= 0 ? line.slice(separator + 3) : line;
  const envelope = separator >= 0 ? line.slice(0, separator) : "";
  const tags = parseTags(payload);
  const msgType = tag(tags, 35);
  if (!msgType) return null;

  const official = tag(tags, 60);
  const envelopeTime = envelope.split(" [")[0] ?? "";
  const unixMs = parseTimestamp(official ?? envelopeTime);
  const envelopeMs = parseTimestamp(envelopeTime);
  if (!Number.isFinite(unixMs)) return null;

  const execType = tag(tags, 150);
  const fixVersion = tag(tags, 8);
  const senderSession = tag(tags, 49);
  const errors: RecordError[] =
    senderSession === "ABC"
      ? [{
          tag: 49,
          reason:
            "ValueError: reserved demo SenderCompID placeholder: 'ABC'",
        }]
      : [];
  const executionTypes =
    fixVersion === "FIX.4.2"
      ? ["1", "2"]
      : fixVersion === "FIX.4.4"
        ? ["F", "G", "H"]
        : ["1", "2", "F", "G", "H"];
  const executionReportType =
    execType === null
      ? ["1", "2"].includes(tag(tags, 39) ?? "") ||
        tag(tags, 31, 32) !== null
        ? "EXECUTION"
        : "ORDER"
      : executionTypes.includes(execType)
        ? "EXECUTION"
        : "ORDER";
  const rtype =
    ["D", "F", "G", "S", "R"].includes(msgType)
      ? "ORDER"
      : msgType === "8"
        ? executionReportType
        : msgType === "AE"
        ? "EXECUTION"
        : "OTHER";
  const sideValue = tag(tags, 54, 624);
  const side =
    sideValue === "1"
      ? "BUY"
      : ["2", "5", "6"].includes(sideValue ?? "")
        ? "SELL"
        : sideValue === "8"
          ? "BOTH"
          : null;
  const operation = operationValues(tags, rtype, side);
  const lifecycle =
    rtype === "ORDER"
      ? tag(tags, 11, 41, 37) ?? stableHash(line)
      : rtype === "EXECUTION"
        ? tag(tags, 17, 571, 37) ?? stableHash(line)
        : stableHash(line);
  const orderLifecycle =
    rtype === "EXECUTION" ? tag(tags, 11, 41, 37) : null;
  const stateCode = tag(tags, 39);
  let state =
    ({
      "0": "CREATED",
      "1": "PARTIALLY_FILLED",
      "2": "FILLED",
      "3": "CLOSED",
      "4": "CANCELLED",
      "5": "ACTIVE",
      "6": "PENDING",
      "7": "SUSPENDED",
      "8": "REJECTED",
      "9": "SUSPENDED",
      A: "PENDING",
      B: "PENDING",
      C: "EXPIRED",
      E: "PENDING",
    } as Record<string, string>)[stateCode ?? ""] ?? "UNKNOWN";
  let terminal = isTerminalState(state);
  let qty =
    operation.qty !== null || operation.px === null
      ? operation.qty
      : rtype === "EXECUTION"
        ? 1
        : rtype === "ORDER"
          ? terminal
            ? 0
            : 1
          : null;
  if (rtype === "ORDER" && qty === null && terminal) {
    qty = 0;
  }
  if (rtype === "ORDER" && state === "UNKNOWN" && qty !== null) {
    state = qty === 0 ? "CANCELLED" : "CREATED";
    terminal = isTerminalState(state);
  }

  const message: ParsedMessage = {
    hash: stableHash(line),
    unixMs,
    unix: toNanos(unixMs),
    recordedMs: Number.isFinite(envelopeMs) ? envelopeMs : unixMs,
    creationMs: Number.isFinite(
      parseTimestamp(tag(tags, 52) ?? ""),
    )
      ? parseTimestamp(tag(tags, 52) ?? "")
      : null,
    previousUnix: null,
    version: 0,
    fixVersion,
    instrument: tag(tags, 48, 55),
    rtype,
    lifecycle,
    orderLifecycle,
    state,
    side,
    px: operation.px,
    qty,
    mic: tag(tags, 207, 100) ?? "UNKNOWN",
    senderSession,
    targetSession: tag(tags, 56),
    account: tag(tags, 1, 109, 115),
    user: tag(tags, 448, 553, 50, 57),
    tif: timeInForce(tag(tags, 59)),
    ccy: tag(tags, 15),
    unit:
      tag(tags, 996) ??
      instrumentQuantityUnit(
        tag(tags, 48, 55),
        tag(tags, 15),
      ),
    orderId: tag(tags, 37),
    clientId: tag(tags, 11, 526, 41),
    venueId: tag(tags, 198, 37),
    rejectReason: null,
    tagCount: tags.size,
    alive: rtype === "ORDER" && !terminal && qty !== 0,
    indicative: ["R", "S"].includes(msgType),
    byteSize: new TextEncoder().encode(line).byteLength,
    pairedExecutionHash: null,
    errors,
  };
  if (message.rtype !== "EXECUTION") {
    return [message];
  }
  const executions =
    message.side === "BOTH"
      ? (["BUY", "SELL"] as const).map((normalizedSide) => ({
          ...message,
          hash: stableHash(
            `${line}|normalized-side=${normalizedSide}`,
          ),
          lifecycle: `${message.lifecycle}:${normalizedSide}`,
          side: normalizedSide,
        }))
      : [message];
  return executions.flatMap((execution) => {
    const remainingQty = remainingQuantity(tags);
    const orderPx = operationValues(
      tags,
      "ORDER",
      execution.side,
    ).px;
    let orderQty =
      remainingQty ??
      (orderPx === null ? null : terminal ? 0 : 1);
    if (orderQty === null && terminal) orderQty = 0;
    let orderState = execution.state;
    if (orderState === "UNKNOWN" && orderQty !== null) {
      orderState = orderQty === 0 ? "CANCELLED" : "CREATED";
    }
    const orderRejectReason =
      orderPx === null &&
      orderQty === null &&
      orderState === "UNKNOWN"
        ? "missing price, quantity, and lifecycle state"
        : null;
    if (orderRejectReason) orderState = "REJECTED";
    const orderHash = stableHash(
      `${execution.hash}|record-type=ORDER`,
    );
    const order: ParsedMessage = {
      ...execution,
      hash: orderHash,
      rtype: "ORDER",
      lifecycle:
        execution.orderLifecycle ?? `order:${orderHash}`,
      orderLifecycle: null,
      state: orderState,
      px: orderPx,
      qty: orderQty,
      rejectReason: orderRejectReason,
      alive:
        !isTerminalState(orderState) && orderQty !== 0,
      pairedExecutionHash:
        execution.state === "FILLED" || remainingQty !== null
          ? execution.hash
          : null,
    };
    return [order, execution];
  });
}

function levels(
  orders: Map<string, ParsedMessage>,
  side: "BUY" | "SELL",
): BookLevel[] {
  const grouped = new Map<
    number,
    {
      qty: number;
      quantityOrders: number;
      orders: number;
      indicativeOrders: number;
      orderHashes: string[];
    }
  >();
  for (const order of orders.values()) {
    if (order.side !== side || order.px === null) continue;
    const current = grouped.get(order.px) ?? {
      qty: 0,
      quantityOrders: 0,
      orders: 0,
      indicativeOrders: 0,
      orderHashes: [],
    };
    if (order.qty !== null) {
      current.qty += order.qty;
      current.quantityOrders += 1;
    }
    current.orders += 1;
    if (order.indicative) current.indicativeOrders += 1;
    current.orderHashes.push(order.hash);
    grouped.set(order.px, current);
  }
  return [...grouped.entries()]
    .sort(([left], [right]) =>
      side === "BUY" ? right - left : left - right,
    )
    .slice(0, 8)
    .map(([px, value]) => ({
      px,
      qty: value.quantityOrders ? value.qty : null,
      orders: value.orders,
      indicativeOrders: value.indicativeOrders,
      indicative: value.indicativeOrders > 0,
      orderHashes: value.orderHashes,
    }));
}

function bookOrder(order: ParsedMessage): BookOrder {
  return {
    hash: order.hash,
    xhash: order.lifecycle,
    unix: order.unix,
    time: new Date(order.unixMs).toISOString(),
    cunix:
      order.creationMs === null ? null : toNanos(order.creationMs),
    punix: order.previousUnix,
    eunix: null,
    sunix: null,
    runix: toNanos(order.recordedMs),
    version: order.version,
    state: order.state,
    mic: order.mic,
    symbol: order.instrument ?? "",
    senderSession: order.senderSession,
    targetSession: order.targetSession,
    instrument: order.instrument,
    account: order.account,
    user: order.user,
    side: order.side,
    tif: order.tif,
    px: order.px,
    ccy: order.ccy,
    qty: order.qty,
    unit: order.unit,
    orderId: order.orderId,
    clientId: order.clientId,
    venueId: order.venueId,
    rejectReason: order.rejectReason,
    indicative: order.indicative,
    hiddenQty: null,
    executionHashes: order.pairedExecutionHash
      ? [order.pairedExecutionHash]
      : [],
  };
}

function bookExecution(execution: ParsedMessage): BookExecution {
  return {
    hash: execution.hash,
    xhash: execution.lifecycle,
    unix: execution.unix,
    time: new Date(execution.unixMs).toISOString(),
    state: execution.state,
    mic: execution.mic,
    instrument: execution.instrument,
    account: execution.account,
    user: execution.user,
    side: execution.side,
    px: execution.px,
    ccy: execution.ccy,
    qty: execution.qty,
    unit: execution.unit,
    senderSession: execution.senderSession,
    targetSession: execution.targetSession,
    orderHashes: execution.orderLifecycle
      ? [execution.orderLifecycle]
      : [],
  };
}

function snapshot(
  instrument: string,
  unixMs: number,
  orders: Map<string, ParsedMessage>,
  executions: ParsedMessage[],
  orderEvents: ParsedMessage[],
  lastTradePx: Record<"BUY" | "SELL", number | null>,
  lastTradeCcy: Record<"BUY" | "SELL", string | null>,
  lastTradeUnit: Record<"BUY" | "SELL", string | null>,
  lastKnownCcy: Record<"BUY" | "SELL", string | null>,
  lastKnownUnit: Record<"BUY" | "SELL", string | null>,
  lastBestPx: Record<"BUY" | "SELL", number | null>,
  sourceUnixMs: number | null = null,
): BookSnapshot {
  const bids = levels(orders, "BUY");
  const asks = levels(orders, "SELL");
  const sideValues = (side: "BUY" | "SELL") =>
    [...orders.values()].filter((order) => order.side === side);
  const stats = (side: "BUY" | "SELL") => {
    const values = sideValues(side);
    const quantified = values.filter(
      (order) => order.qty !== null,
    );
    const priced = values.filter(
      (order) =>
        order.px !== null &&
        order.qty !== null &&
        order.qty > 0,
    );
    const qty = quantified.length
      ? quantified.reduce(
          (total, order) => total + (order.qty ?? 0),
          0,
        )
      : null;
    const vwapQty = priced.reduce(
      (total, order) => total + (order.qty ?? 0),
      0,
    );
    return {
      count: values.length,
      qty,
      vwap: vwapQty
        ? priced.reduce(
            (total, order) =>
              total + (order.px ?? 0) * (order.qty ?? 0),
            0,
          ) / vwapQty
        : null,
      vwapQty,
    };
  };
  const bid = stats("BUY");
  const ask = stats("SELL");
  const currentBidPx = bids[0]?.px ?? null;
  const currentAskPx = asks[0]?.px ?? null;
  if (currentBidPx !== null) lastBestPx.BUY = currentBidPx;
  if (currentAskPx !== null) lastBestPx.SELL = currentAskPx;
  const bidPx = currentBidPx ?? lastBestPx.BUY;
  const askPx = currentAskPx ?? lastBestPx.SELL;
  const spread =
    bidPx === null || askPx === null ? null : askPx - bidPx;
  const totalQty = (bid.qty ?? 0) + (ask.qty ?? 0);
  const vwapQty = bid.vwapQty + ask.vwapQty;
  const lastExecPrices = [
    lastTradePx.BUY,
    lastTradePx.SELL,
  ].filter((value): value is number => value !== null);
  const instrumentCcy = instrumentQuoteCurrency(instrument);
  const bidCcy = lastKnownCcy.BUY ?? instrumentCcy;
  const askCcy = lastKnownCcy.SELL ?? instrumentCcy;
  const instrumentUnit = instrumentQuantityUnit(
    instrument,
    instrumentCcy,
  );
  const bidUnit = lastKnownUnit.BUY ?? instrumentUnit;
  const askUnit = lastKnownUnit.SELL ?? instrumentUnit;
  const bidLastCcy =
    lastTradePx.BUY === null
      ? null
      : lastTradeCcy.BUY ?? bidCcy;
  const askLastCcy =
    lastTradePx.SELL === null
      ? null
      : lastTradeCcy.SELL ?? askCcy;
  return {
    unix: toNanos(unixMs),
    sunix: sourceUnixMs === null ? null : toNanos(sourceUnixMs),
    time: new Date(unixMs).toISOString(),
    instrument,
    ccy: bidCcy ?? askCcy,
    unit:
      lastTradeUnit.BUY ??
      lastTradeUnit.SELL ??
      bidUnit ??
      askUnit,
    bids,
    asks,
    liveOrders: [...orders.values()].map(bookOrder),
    orderEvents: orderEvents.map(bookOrder),
    bidOrders: bid.count,
    askOrders: ask.count,
    bidExecutions: executions.filter(
      (execution) => execution.side === "BUY",
    ).length,
    askExecutions: executions.filter(
      (execution) => execution.side === "SELL",
    ).length,
    bidExecutionEvents: executions
      .filter((execution) => execution.side === "BUY")
      .map(bookExecution),
    askExecutionEvents: executions
      .filter((execution) => execution.side === "SELL")
      .map(bookExecution),
    bidQty: bid.qty,
    askQty: ask.qty,
    bidCcy,
    askCcy,
    bidUnit,
    askUnit,
    bidVwap: bid.vwap,
    askVwap: ask.vwap,
    bidLastBestPx: lastBestPx.BUY,
    askLastBestPx: lastBestPx.SELL,
    bidLastPx: lastTradePx.BUY,
    askLastPx: lastTradePx.SELL,
    bidLastCcy,
    askLastCcy,
    bidLastUnit: lastTradeUnit.BUY,
    askLastUnit: lastTradeUnit.SELL,
    vwap:
      vwapQty && (bid.vwap !== null || ask.vwap !== null)
        ? (
            (bid.vwap ?? 0) * bid.vwapQty +
            (ask.vwap ?? 0) * ask.vwapQty
          ) / vwapQty
        : null,
    lastExecPx: lastExecPrices.length
      ? lastExecPrices.reduce((total, value) => total + value, 0) /
        lastExecPrices.length
      : null,
    spread,
    midPx:
      bidPx === null && askPx === null
        ? null
        : bidPx === null
          ? askPx
          : askPx === null
            ? bidPx
        : (bidPx + askPx) / 2,
    imbalance: totalQty
      ? ((bid.qty ?? 0) - (ask.qty ?? 0)) / totalQty
      : null,
  };
}

function generateBooks(messages: ParsedMessage[]) {
  const snapshots: Record<string, BookSnapshot[]> = {};
  const instruments = [
    ...new Set(
      messages
        .map((message) => message.instrument)
        .filter((value): value is string => Boolean(value)),
    ),
  ].sort();

  for (const instrument of instruments) {
    const selected = messages
      .filter(
        (message) =>
          message.instrument === instrument &&
          message.rtype !== "OTHER",
      )
      .sort(
        (left, right) =>
          left.unixMs - right.unixMs ||
          (left.rtype === "ORDER" ? 0 : 1) -
            (right.rtype === "ORDER" ? 0 : 1) ||
          left.hash.localeCompare(right.hash),
    );
    const orders = new Map<string, ParsedMessage>();
    const lastWorkingOrders = new Map<string, ParsedMessage>();
    let executions: ParsedMessage[] = [];
    let orderEvents: ParsedMessage[] = [];
    let executionHashes = new Set<string>();
    const lastTradePx: Record<"BUY" | "SELL", number | null> = {
      BUY: null,
      SELL: null,
    };
    const lastTradeCcy: Record<"BUY" | "SELL", string | null> = {
      BUY: null,
      SELL: null,
    };
    const lastKnownCcy: Record<"BUY" | "SELL", string | null> = {
      BUY: instrumentQuoteCurrency(instrument),
      SELL: instrumentQuoteCurrency(instrument),
    };
    const lastTradeUnit: Record<"BUY" | "SELL", string | null> = {
      BUY: null,
      SELL: null,
    };
    const defaultUnit = instrumentQuantityUnit(
      instrument,
      instrumentQuoteCurrency(instrument),
    );
    const lastKnownUnit: Record<"BUY" | "SELL", string | null> = {
      BUY: defaultUnit,
      SELL: defaultUnit,
    };
    const lastBestPx: Record<"BUY" | "SELL", number | null> = {
      BUY: null,
      SELL: null,
    };
    const timeline: BookSnapshot[] = [];
    let currentUnix: number | null = null;
    let changed = false;

    for (const message of selected) {
      if (currentUnix !== null && message.unixMs !== currentUnix) {
        if (changed) {
          timeline.push(
            snapshot(
              instrument,
              currentUnix,
              orders,
              executions,
              orderEvents,
              lastTradePx,
              lastTradeCcy,
              lastTradeUnit,
              lastKnownCcy,
              lastKnownUnit,
              lastBestPx,
            ),
          );
        }
        if (orders.size) {
          const hourMs = 60 * 60 * 1000;
          let boundary =
            (Math.floor(currentUnix / hourMs) + 1) * hourMs;
          while (boundary < message.unixMs) {
            timeline.push(
              snapshot(
                instrument,
                boundary,
                orders,
                [],
                [],
                lastTradePx,
                lastTradeCcy,
                lastTradeUnit,
                lastKnownCcy,
                lastKnownUnit,
                lastBestPx,
                currentUnix,
              ),
            );
            boundary += hourMs;
          }
        }
        changed = false;
        executions = [];
        orderEvents = [];
        executionHashes = new Set<string>();
      }
      currentUnix = message.unixMs;
      if (
        message.ccy &&
        (message.side === "BUY" || message.side === "SELL")
      ) {
        lastKnownCcy[message.side] = message.ccy;
      }
      if (
        message.unit &&
        (message.side === "BUY" || message.side === "SELL")
      ) {
        lastKnownUnit[message.side] = message.unit;
      }
      if (message.rtype === "ORDER") {
        const previous = orders.get(message.lifecycle);
        let nextQty = message.qty ?? previous?.qty ?? null;
        let nextState = message.state;
        if (nextQty === null && isTerminalState(nextState)) {
          nextQty = 0;
        }
        const effectiveSide = message.side ?? previous?.side ?? null;
        const sideLastPx =
          effectiveSide === "BUY" || effectiveSide === "SELL"
            ? lastTradePx[effectiveSide] ??
              lastBestPx[effectiveSide]
            : null;
        const nextPx =
          message.px ??
          previous?.px ??
          (nextQty !== null ? sideLastPx : null);
        if (nextState === "UNKNOWN" && nextQty !== null) {
          nextState = nextQty === 0 ? "CANCELLED" : "CREATED";
        }
        if (
          previous?.state === "CREATED" &&
          nextState === "CREATED"
        ) {
          nextState = "ACTIVE";
        }
        let rejectReason = message.rejectReason;
        if (
          nextPx === null &&
          nextQty === null &&
          nextState === "UNKNOWN"
        ) {
          nextState = "REJECTED";
          rejectReason =
            "book replay rejected order: missing price, quantity, " +
            "and lifecycle state after lifecycle completion";
        } else if (nextState === "REJECTED" && !rejectReason) {
          rejectReason =
            "book replay retained a source-rejected order without " +
            "a venue reason";
        }
        const updated = {
          ...message,
          orderId: message.orderId ?? previous?.orderId ?? null,
          clientId: message.clientId ?? previous?.clientId ?? null,
          venueId: message.venueId ?? previous?.venueId ?? null,
          side: message.side ?? previous?.side ?? null,
          px: nextPx,
          ccy:
            message.ccy ??
            previous?.ccy ??
            (effectiveSide === "BUY" || effectiveSide === "SELL"
              ? lastTradeCcy[effectiveSide] ??
                lastKnownCcy[effectiveSide]
              : null),
          qty: nextQty,
          unit:
            message.unit ??
            previous?.unit ??
            (effectiveSide === "BUY" || effectiveSide === "SELL"
              ? lastTradeUnit[effectiveSide] ??
                lastKnownUnit[effectiveSide]
              : null),
          state: nextState,
          rejectReason,
          indicative:
            message.indicative || previous?.indicative === true,
          previousUnix: previous?.unix ?? null,
          version: previous ? previous.version + 1 : message.version,
          alive:
            !isTerminalState(nextState) && nextQty !== 0,
        };
        if (
          updated.alive &&
          (updated.px !== null || updated.qty !== null)
        ) {
          orders.set(message.lifecycle, updated);
          lastWorkingOrders.set(message.lifecycle, updated);
        } else {
          orders.delete(message.lifecycle);
        }
        orderEvents.push(updated);
        changed = true;
      } else if (message.rtype === "EXECUTION") {
        if (executionHashes.has(message.hash)) continue;
        const linkedOrder = message.orderLifecycle
          ? lastWorkingOrders.get(message.orderLifecycle) ??
            orders.get(message.orderLifecycle) ??
            orderEvents.findLast(
              (order) =>
                order.lifecycle === message.orderLifecycle &&
                order.px !== null,
            )
          : undefined;
        const execution =
          message.state === "FILLED" && linkedOrder?.px !== null &&
          linkedOrder?.px !== undefined
            ? {
                ...message,
                px: linkedOrder.px,
                ccy: linkedOrder.ccy ?? message.ccy,
                unit: linkedOrder.unit ?? message.unit,
              }
            : message;
        executions.push(execution);
        executionHashes.add(message.hash);
        if (
          execution.px !== null &&
          (execution.side === "BUY" || execution.side === "SELL")
        ) {
          lastTradePx[execution.side] = execution.px;
          lastTradeCcy[execution.side] =
            execution.ccy ?? lastKnownCcy[execution.side];
        }
        if (
          execution.qty !== null &&
          (execution.side === "BUY" || execution.side === "SELL")
        ) {
          lastTradeUnit[execution.side] =
            execution.unit ?? lastKnownUnit[execution.side];
        }
        if (message.orderLifecycle) {
          const order = linkedOrder;
          if (order?.pairedExecutionHash === message.hash) {
            changed = true;
            continue;
          }
          if (message.state === "FILLED") {
            orders.delete(message.orderLifecycle);
          } else if (
            message.qty !== null &&
            order?.qty !== null &&
            order?.qty !== undefined
          ) {
            const remaining = Math.max(0, order.qty - message.qty);
            if (remaining === 0) {
              orders.delete(message.orderLifecycle);
            } else {
              orders.set(message.orderLifecycle, {
                ...order,
                hash: stableHash(
                  `${order.hash}|execution=${message.hash}`,
                ),
                unixMs: message.unixMs,
                unix: message.unix,
                qty: remaining,
              });
            }
          }
        }
        changed = true;
      }
    }
    if (changed && currentUnix !== null) {
      timeline.push(
        snapshot(
          instrument,
          currentUnix,
          orders,
          executions,
          orderEvents,
          lastTradePx,
          lastTradeCcy,
          lastTradeUnit,
          lastKnownCcy,
          lastKnownUnit,
          lastBestPx,
        ),
      );
    }
    snapshots[instrument] = timeline;
  }
  return { instruments, snapshots };
}

export async function processFixInput(
  input: ArrayBuffer,
  source: string,
  onProgress: (progress: Progress) => void,
): Promise<DemoDataset> {
  onProgress({
    progress: 8,
    stages: stageState("unpack"),
    message: "Detecting ZIP archive or plain text capture",
  });
  const contents: string[] = [];
  const bytes = new Uint8Array(input);
  const zipped =
    source.toLowerCase().endsWith(".zip") ||
    (bytes[0] === 0x50 && bytes[1] === 0x4b);
  if (zipped) {
    const zip = await JSZip.loadAsync(input);
    const members = Object.values(zip.files).filter((file) => !file.dir);
    for (let index = 0; index < members.length; index += 1) {
      contents.push(await members[index].async("text"));
      onProgress({
        progress: 10 + Math.round(((index + 1) / members.length) * 15),
        stages: stageState("unpack"),
        message: `Reading ${members[index].name}`,
      });
    }
  } else {
    contents.push(new TextDecoder().decode(input));
    onProgress({
      progress: 25,
      stages: stageState("unpack"),
      message: `Reading plain text capture ${source}`,
    });
  }
  await pipelineStepDelay();

  onProgress({
    progress: 28,
    stages: stageState("parse", ["unpack"]),
    message: "Parsing captured FIX fields",
  });
  const lines = contents.flatMap((content) =>
    content.split(/\r?\n/).filter(Boolean),
  );
  const parsed: ParsedMessage[] = [];
  let invalidLineCount = 0;
  for (let index = 0; index < lines.length; index += 1) {
    const messages = parseLine(lines[index]);
    if (messages) parsed.push(...messages);
    else invalidLineCount += 1;
    if (index % 250 === 0) {
      onProgress({
        progress: 28 + Math.round((index / lines.length) * 32),
        stages: stageState("parse", ["unpack"]),
        message: `${index.toLocaleString()} / ${lines.length.toLocaleString()} lines`,
      });
      await new Promise(requestAnimationFrame);
    }
  }
  await pipelineStepDelay();

  const sortValue = (message: ParsedMessage) => [
    message.unixMs,
    message.rtype === "ORDER"
      ? 0
      : message.rtype === "EXECUTION"
        ? 1
        : 2,
    message.px === null
      ? Number.POSITIVE_INFINITY
      : message.side === "SELL"
        ? message.px
        : -message.px,
    message.qty === null
      ? Number.POSITIVE_INFINITY
      : -message.qty,
  ] as const;
  const sortMessages = (messages: ParsedMessage[]) =>
    messages.sort(
      (left, right) =>
        sortValue(left)[0] - sortValue(right)[0] ||
        sortValue(left)[1] - sortValue(right)[1] ||
        sortValue(left)[2] - sortValue(right)[2] ||
        sortValue(left)[3] - sortValue(right)[3] ||
        left.hash.localeCompare(right.hash),
    );
  const grouped = new Map<string, ParsedMessage[]>();
  for (const message of parsed) {
    const instrument = message.instrument ?? "UNKNOWN";
    const values = grouped.get(instrument) ?? [];
    values.push(message);
    grouped.set(instrument, values);
  }
  const groups = [...grouped.entries()].sort(([left], [right]) =>
    left.localeCompare(right),
  );
  const tasks: InstrumentPipelineTask[] = groups.map(
    ([instrument, messages]) => ({
      instrument,
      records: messages.length,
      normalize: "waiting",
      books: "waiting",
      orders: "waiting",
      executions: "waiting",
      trades: "waiting",
      bookRows: 0,
      orderRows: 0,
      executionRows: 0,
      tradeRows: 0,
    }),
  );
  const publishTasks = (message: string) => {
    const taskStatus = (
      field:
        | "normalize"
        | "books"
        | "orders"
        | "executions"
        | "trades",
    ): PipelineStage["status"] => {
      if (tasks.every((task) => task[field] === "done")) return "done";
      if (tasks.some((task) => task[field] === "active")) return "active";
      return "waiting";
    };
    const completed = tasks.reduce(
      (total, task) =>
        total +
        Number(task.normalize === "done") +
        Number(task.books === "done") +
        Number(task.orders === "done") +
        Number(task.executions === "done") +
        Number(task.trades === "done"),
      0,
    );
    const taskProgress = tasks.length
      ? completed / (tasks.length * 5)
      : 1;
    onProgress({
      progress: 62 + Math.round(taskProgress * 38),
      stages: initialStages.map((stage) => ({
        ...stage,
        status:
          stage.id === "unpack" || stage.id === "parse"
            ? "done"
            : taskStatus(stage.id),
        tasks:
          stage.id === "normalize"
            ? tasks.map((task) => ({ ...task }))
            : undefined,
      })),
      message,
    });
  };
  publishTasks(
    `Fanning out ${parsed.length.toLocaleString()} records across ${groups.length} instruments`,
  );
  const results = await Promise.all(
    groups.map(async ([instrument, messages], index) => {
      tasks[index].normalize = "active";
      publishTasks(`Normalizing ${instrument}`);
      await pipelineStepDelay();
      const unique = [
        ...new Map(
          messages.map((message) => [
            `${message.rtype}:${message.hash}`,
            message,
          ]),
        ).values(),
      ];
      sortMessages(unique);
      tasks[index].normalize = "done";
      tasks[index].books = "active";
      publishTasks(`Replaying ${instrument} book`);
      await pipelineStepDelay();
      const generated = generateBooks(unique);
      tasks[index].books = "done";
      const instrumentSnapshots = Object.values(
        generated.snapshots,
      ).flat();
      tasks[index].bookRows = instrumentSnapshots.length;
      tasks[index].orders = "active";
      tasks[index].executions = "active";
      tasks[index].trades = "active";
      publishTasks(
        `Book ready; materializing ${instrument} Orders, Executions, and Trades in parallel`,
      );
      await pipelineStepDelay();
      await Promise.all([
        (async () => {
          await pipelineStepDelay();
          tasks[index].orderRows = instrumentSnapshots.reduce(
            (total, snapshot) =>
              total + snapshot.orderEvents.length,
            0,
          );
          tasks[index].orders = "done";
          publishTasks(`${instrument} Order table ready`);
        })(),
        (async () => {
          await pipelineStepDelay();
          tasks[index].executionRows = instrumentSnapshots.reduce(
            (total, snapshot) =>
              total +
              snapshot.bidExecutionEvents.length +
              snapshot.askExecutionEvents.length,
            0,
          );
          tasks[index].executions = "done";
          publishTasks(`${instrument} Execution table ready`);
        })(),
        (async () => {
          await pipelineStepDelay();
          tasks[index].tradeRows = new Set(
            instrumentSnapshots.flatMap((snapshot) => [
              ...snapshot.bidExecutionEvents,
              ...snapshot.askExecutionEvents,
            ]).map((execution) => execution.unix),
          ).size;
          tasks[index].trades = "done";
          publishTasks(`${instrument} Trade table ready`);
        })(),
      ]);
      publishTasks(`${instrument} discovery tables ready`);
      return {
        messages: unique,
        snapshots: generated.snapshots,
      };
    }),
  );
  const unique = sortMessages(
    results.flatMap((result) => result.messages),
  );
  const instruments = [...grouped.keys()]
    .filter((instrument) => instrument !== "UNKNOWN")
    .sort();
  const snapshots = Object.assign(
    {},
    ...results.map((result) => result.snapshots),
  ) as Record<string, BookSnapshot[]>;
  const parseErrors =
    invalidLineCount +
    unique.filter((message) => message.errors.length > 0).length;

  onProgress({
    progress: 100,
    stages: initialStages.map((stage) => ({
      ...stage,
      status: "done",
      tasks:
        stage.id === "normalize"
          ? tasks.map((task) => ({ ...task }))
          : undefined,
    })),
    message: "Capture ready for exploration",
  });

  const hashQualityByType = [
    ...new Set(unique.map((message) => message.rtype)),
  ]
    .sort()
    .map((recordType) => {
      const records = unique.filter(
        (message) => message.rtype === recordType,
      );
      const uniqueKeys = new Set(
        records.map((message) => `${recordType}:${message.hash}`),
      ).size;
      return {
        recordType,
        records: records.length,
        unique: uniqueKeys,
        duplicates: records.length - uniqueKeys,
        rate: records.length ? uniqueKeys / records.length : 0,
      };
    });

  return {
    source,
    generatedAt: new Date().toISOString(),
    messageCount: unique.length,
    orderCount: unique.filter((message) => message.rtype === "ORDER")
      .length,
    executionCount: unique.filter(
      (message) => message.rtype === "EXECUTION",
    ).length,
    parseErrors,
    sourceBytes: lines.reduce(
      (total, line) =>
        total + new TextEncoder().encode(line).byteLength,
      0,
    ),
    instruments,
    records: unique
      .slice()
      .reverse()
      .map((message) => ({
        hash: message.hash,
        xhash: message.lifecycle,
        unix: message.unix,
        time: new Date(message.unixMs).toISOString(),
        recordedTime: new Date(message.recordedMs).toISOString(),
        category:
          message.rtype === "ORDER" || message.rtype === "EXECUTION"
            ? "market"
            : message.rtype.toLowerCase(),
        instrument: message.instrument,
        symbol: message.instrument,
        rtype: message.rtype,
        fixVersion: message.fixVersion,
        state: message.state,
        side: message.side,
        mic: message.mic,
        senderSession: message.senderSession,
        targetSession: message.targetSession,
        account: message.account,
        user: message.user,
        tif: message.tif,
        px: message.px,
        ccy: message.ccy,
        qty: message.qty,
        unit: message.unit,
        version: message.version,
        byteSize: message.byteSize,
        errorCount: message.errors.length,
        errors: message.errors,
        tagCount: message.tagCount,
      })),
    quality: {
      inputRows: lines.length,
      uniqueMessages: hashQualityByType.reduce(
        (total, quality) => total + quality.unique,
        0,
      ),
      duplicateMessages: lines.length - new Set(lines).size,
      parseErrorRate: unique.length ? parseErrors / unique.length : 0,
      messagePartitions: new Set(
        unique.map(
          (message) =>
            `${message.instrument ?? "UNKNOWN"}/${
              new Date(message.unixMs).toISOString().slice(0, 10)
            }`,
        ),
      ).size,
      bookSnapshots: Object.values(snapshots).reduce(
        (total, timeline) => total + timeline.length,
        0,
      ),
      orderTableRows: tasks.reduce(
        (total, task) => total + task.orderRows,
        0,
      ),
      executionTableRows: tasks.reduce(
        (total, task) => total + task.executionRows,
        0,
      ),
      tradeTableRows: tasks.reduce(
        (total, task) => total + task.tradeRows,
        0,
      ),
      matchedTradeRows: 0,
      orderTablePartitions: tasks.filter(
        (task) => task.orderRows > 0,
      ).length,
      executionTablePartitions: tasks.filter(
        (task) => task.executionRows > 0,
      ).length,
      tradeTablePartitions: tasks.filter(
        (task) => task.tradeRows > 0,
      ).length,
      datePartitions: new Set(
        unique.map((message) =>
          new Date(message.unixMs).toISOString().slice(0, 10),
        ),
      ).size,
      hashQualityByType,
    },
    snapshots,
  };
}

export const processFixZip = processFixInput;

export function idleStages(): PipelineStage[] {
  return initialStages.map((stage) => ({
    ...stage,
    status: "done",
  }));
}
