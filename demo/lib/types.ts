export type BookLevel = {
  px: number;
  qty: number | null;
  orders: number;
  indicative: boolean;
  indicativeOrders: number;
  orderHashes: string[];
};

export type BookOrder = {
  hash: string;
  xhash: string;
  unix: string;
  time: string;
  cunix: string | null;
  punix: string | null;
  eunix: string | null;
  sunix: string | null;
  runix: string;
  version: number;
  state: string;
  mic: string;
  symbol: string;
  senderSession: string | null;
  targetSession: string | null;
  instrument: string | null;
  account: string | null;
  user: string | null;
  side: string | null;
  tif: string | null;
  px: number | null;
  ccy: string | null;
  qty: number | null;
  unit: string | null;
  orderId: string | null;
  clientId: string | null;
  venueId: string | null;
  rejectReason: string | null;
  indicative: boolean;
  hiddenQty: number | null;
  executionHashes: string[];
};

export type BookExecution = {
  hash: string;
  xhash: string;
  unix: string;
  time: string;
  state: string;
  mic: string;
  instrument: string | null;
  account: string | null;
  user: string | null;
  side: string | null;
  px: number | null;
  ccy: string | null;
  qty: number | null;
  unit: string | null;
  senderSession: string | null;
  targetSession: string | null;
  orderHashes: string[];
};

export type BookSnapshot = {
  unix: string;
  sunix: string | null;
  time: string;
  instrument: string;
  ccy: string | null;
  unit: string | null;
  bids: BookLevel[];
  asks: BookLevel[];
  liveOrders: BookOrder[];
  orderEvents: BookOrder[];
  bidOrders: number;
  askOrders: number;
  bidExecutions: number;
  askExecutions: number;
  bidExecutionEvents: BookExecution[];
  askExecutionEvents: BookExecution[];
  bidQty: number | null;
  askQty: number | null;
  bidCcy: string | null;
  askCcy: string | null;
  bidUnit: string | null;
  askUnit: string | null;
  bidVwap: number | null;
  askVwap: number | null;
  bidLastBestPx: number | null;
  askLastBestPx: number | null;
  bidLastPx: number | null;
  askLastPx: number | null;
  bidLastCcy: string | null;
  askLastCcy: string | null;
  bidLastUnit: string | null;
  askLastUnit: string | null;
  vwap: number | null;
  lastExecPx: number | null;
  spread: number | null;
  midPx: number | null;
  imbalance: number | null;
};

export type PipelineQuality = {
  inputRows: number;
  uniqueMessages: number;
  duplicateMessages: number;
  parseErrorRate: number;
  messagePartitions: number;
  bookSnapshots: number;
  orderTableRows: number;
  executionTableRows: number;
  tradeTableRows: number;
  matchedTradeRows: number;
  orderTablePartitions: number;
  executionTablePartitions: number;
  tradeTablePartitions: number;
  datePartitions: number;
  hashQualityByType: HashQuality[];
};

export type HashQuality = {
  recordType: string;
  records: number;
  unique: number;
  duplicates: number;
  rate: number;
};

export type DatasetSummary = {
  inputRows: number;
  messageCount: number;
  uniqueMessages: number;
  duplicateMessages: number;
  orderCount: number;
  executionCount: number;
  cancelledCount: number;
  filledCount: number;
  parseErrors: number;
  parseErrorRate: number;
  sourceBytes: number;
  messagePartitions: number;
  bookSnapshots: number;
  orderTableRows: number;
  executionTableRows: number;
  tradeTableRows: number;
  matchedTradeRows: number;
  orderTablePartitions: number;
  executionTablePartitions: number;
  tradeTablePartitions: number;
  scheduledSnapshots: number;
  datePartitions: number;
  instrumentCount: number;
  hashQualityByType: HashQuality[];
};

export type InstrumentStatistics = {
  symbol: string;
  messageRows: number;
  bookRows: number;
  orderRows: number;
  executionRows: number;
  tradeRows: number;
  snapshotCount: number;
  eventSnapshots: number;
  scheduledSnapshots: number;
  firstTime: string | null;
  lastTime: string | null;
  maxBidOrders: number;
  maxAskOrders: number;
  executionEvents: number;
  averageSpread: number | null;
  crossedSnapshots: number;
};

export type DatasetManifest = {
  source: string;
  generatedAt: string;
  summary: DatasetSummary;
  recordPageSize: number;
  recordPageCount: number;
  recordIndexUrl: string;
  recordPageUrlTemplate: string;
  bookUrlTemplate: string;
  auditPageSize: number;
  auditIndexUrl: string;
  auditOrderPageUrlTemplate: string;
  auditExecutionPageUrlTemplate: string;
  tradeUrl: string;
  instruments: InstrumentStatistics[];
};

export type AuditKind = "orders" | "executions";

export type AuditIndexEntry = {
  kind: AuditKind;
  hash: string;
  xhash: string;
  unix: string;
  time: string;
  bookUnix: string;
  bookTime: string;
  instrument: string;
  side: string | null;
  state: string;
  px: number | null;
  qty: number | null;
  account: string | null;
  orderId: string | null;
  clientId: string | null;
  venueId: string | null;
  links: string[];
  linkedCount: number;
  page: number;
  index: number;
};

export type AuditIndex = {
  orders: AuditIndexEntry[];
  executions: AuditIndexEntry[];
};

export type AuditBookProvenance = {
  bookHash: string;
  bookXhash: string;
  bookUnix: string;
  bookTime: string;
  bookSunix: string | null;
  bookInstrument: string;
  bookSide: string;
};

export type AuditOrder = BookOrder &
  AuditBookProvenance & {
    linkedExecutions: string[];
  };

export type AuditExecution = BookExecution & AuditBookProvenance;

export type AuditPage<T> = {
  page: number;
  records: T[];
};

export type TradeRecord = {
  hash: string;
  xhash: string;
  unix: string;
  time: string;
  bookHash: string;
  bookUnix: string;
  instrument: string;
  state: string;
  mic: string;
  side: string | null;
  px: number | null;
  ccy: string | null;
  qty: number | null;
  unit: string | null;
  buyQty: number | null;
  sellQty: number | null;
  netQty: number | null;
  buyCount: number;
  sellCount: number;
  buyExecutions: BookExecution[];
  sellExecutions: BookExecution[];
};

export type TradeDataset = {
  trades: TradeRecord[];
};

export type RecordPreview = {
  hash: string;
  xhash: string;
  unix: string;
  time: string;
  recordedTime: string | null;
  category: string;
  instrument: string | null;
  symbol: string | null;
  rtype: string;
  fixVersion: string | null;
  state: string;
  side: string | null;
  mic: string;
  senderSession: string | null;
  targetSession: string | null;
  account: string | null;
  user: string | null;
  tif: string | null;
  px: number | null;
  ccy: string | null;
  qty: number | null;
  unit: string | null;
  version: number;
  byteSize: number;
  errorCount: number;
  errors: RecordError[];
  tagCount: number;
};

export type RecordError = {
  tag: number | null;
  reason: string;
};

export type RecordIndexEntry = Pick<
  RecordPreview,
  | "hash"
  | "xhash"
  | "unix"
  | "time"
  | "instrument"
  | "symbol"
  | "rtype"
  | "state"
  | "side"
  | "senderSession"
  | "targetSession"
  | "account"
  | "user"
  | "errorCount"
> & {
  page: number;
  index: number;
};

export type RecordPage = {
  page: number;
  records: RecordPreview[];
};

export type InstrumentBook = {
  instrument: string;
  statistics: InstrumentStatistics;
  snapshots: BookSnapshot[];
};

export type DemoDataset = {
  source: string;
  generatedAt: string;
  messageCount: number;
  executionCount: number;
  orderCount: number;
  parseErrors: number;
  sourceBytes: number;
  instruments: string[];
  records: RecordPreview[];
  quality: PipelineQuality;
  snapshots: Record<string, BookSnapshot[]>;
};

export type PipelineStage = {
  id:
    | "unpack"
    | "parse"
    | "normalize"
    | "books"
    | "orders"
    | "executions"
    | "trades";
  label: string;
  detail: string;
  status: "waiting" | "active" | "done" | "error";
  tasks?: InstrumentPipelineTask[];
};

export type InstrumentPipelineTask = {
  instrument: string;
  records: number;
  normalize: PipelineStage["status"];
  books: PipelineStage["status"];
  orders: PipelineStage["status"];
  executions: PipelineStage["status"];
  trades: PipelineStage["status"];
  bookRows: number;
  orderRows: number;
  executionRows: number;
  tradeRows: number;
};
