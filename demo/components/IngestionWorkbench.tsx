"use client";

import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  Database,
  FileSearch,
  Filter,
  Gauge,
  Hash,
  Layers3,
  ListTree,
  Plus,
  Shuffle,
  RefreshCw,
  Search,
  ShieldCheck,
  TableProperties,
  UploadCloud,
  X,
} from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { idleStages, processFixInput } from "@/lib/fix";
import { fetchRecordIndex, fetchRecordPage } from "@/lib/disk-data";
import { useDiskManifest } from "@/hooks/use-disk-manifest";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import type {
  DatasetManifest,
  DatasetSummary,
  DemoDataset,
  InstrumentStatistics,
  PipelineStage,
  RecordIndexEntry,
  RecordPreview,
} from "@/lib/types";
import {
  cn,
  formatBytes,
  formatCompact,
  formatPrice,
  formatUtcDate,
  formatUtcDateTime,
  formatUtcTime,
} from "@/lib/utils";

const numberFormat = new Intl.NumberFormat("en-US");

export function IngestionWorkbench() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [revision, setRevision] = useState(() => Date.now());
  const { manifest, loading, error: manifestError } =
    useDiskManifest(revision);
  const [recordIndex, setRecordIndex] = useState<RecordIndexEntry[]>([]);
  const [indexLoading, setIndexLoading] = useState(true);
  const [uploaded, setUploaded] = useState<DemoDataset | null>(null);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState(0);
  const [stages, setStages] = useState<PipelineStage[]>(idleStages);
  const [status, setStatus] = useState("Disk dataset ready");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!manifest) return;
    const controller = new AbortController();
    setIndexLoading(true);
    fetchRecordIndex(manifest, revision, controller.signal)
      .then(setRecordIndex)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            reason instanceof Error
              ? reason.message
              : "Unable to read the record index",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setIndexLoading(false);
      });
    return () => controller.abort();
  }, [manifest, revision]);

  const summary = uploaded
    ? uploadedSummary(uploaded)
    : manifest?.summary;
  const hashQuality = hashQualityTotals(summary);

  async function runInput(input: ArrayBuffer, source: string) {
    setRunning(true);
    setError(null);
    try {
      const data = await processFixInput(
        input,
        source,
        ({ progress: next, stages: nextStages, message }) => {
          setProgress(next);
          setStages(nextStages);
          setStatus(message);
        },
      );
      setUploaded(data);
      setStatus(`${source} normalized in this browser`);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Unable to parse the FIX source",
      );
      setStatus("Pipeline stopped");
    } finally {
      setRunning(false);
    }
  }

  async function handleFile(file: File) {
    await runInput(await file.arrayBuffer(), file.name);
  }

  async function loadSample() {
    setStatus("Reading the bundled capture from disk");
    const response = await fetch(
      `/fix_logs.txt.zip?revision=${Date.now()}`,
      { cache: "no-store" },
    );
    if (!response.ok) {
      setError("Unable to read the bundled capture");
      return;
    }
    await runInput(await response.arrayBuffer(), "fix_logs.txt.zip");
  }

  function refreshDisk() {
    setUploaded(null);
    setError(null);
    setStatus("Refreshing manifest and record index");
    setRevision(Date.now());
  }

  return (
    <div className="workspace-page">
      <input
        ref={inputRef}
        hidden
        type="file"
        accept=".zip,.txt,.log,application/zip,text/plain"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void handleFile(file);
          event.currentTarget.value = "";
        }}
      />
      <PageHeader
        uploaded={uploaded}
        running={running}
        onRefresh={refreshDisk}
        onUpload={() => inputRef.current?.click()}
      />

      <section className="ops-kpi-grid">
        <OpsMetric
          icon={<Database size={16} />}
          label="Messages"
          value={summary?.messageCount}
          trend="deduplicated observations"
          loading={loading}
        />
        <OpsMetric
          icon={<Hash size={16} />}
          label="Hash uniqueness"
          value={
            summary
              ? `${hashQuality.rate.toFixed(2)}%`
              : undefined
          }
          trend={`${hashQuality.duplicates} record-key duplicates across ${hashQuality.types} types`}
          loading={loading}
        />
        <OpsMetric
          icon={<ShieldCheck size={16} />}
          label="Parse success"
          value={
            summary
              ? `${((1 - summary.parseErrorRate) * 100).toFixed(2)}%`
              : undefined
          }
          trend={`${summary?.parseErrors ?? 0} records need review`}
          tone={summary?.parseErrors ? "warning" : "success"}
          loading={loading}
        />
        <OpsMetric
          icon={<Layers3 size={16} />}
          label="Partitions"
          value={summary?.messagePartitions}
          trend={`${summary?.instrumentCount ?? 0} instruments`}
          loading={loading}
        />
        <OpsMetric
          icon={<Gauge size={16} />}
          label="Book states"
          value={summary?.bookSnapshots}
          trend={`${summary?.scheduledSnapshots ?? 0} scheduled`}
          loading={loading}
        />
        <OpsMetric
          icon={<ListTree size={16} />}
          label="Order discovery"
          value={summary?.orderTableRows}
          trend={`${summary?.orderTablePartitions ?? 0} Parquet partitions`}
          loading={loading}
        />
        <OpsMetric
          icon={<TableProperties size={16} />}
          label="Execution discovery"
          value={summary?.executionTableRows}
          trend={`${summary?.executionTablePartitions ?? 0} Parquet partitions`}
          loading={loading}
        />
        <OpsMetric
          icon={<Shuffle size={16} />}
          label="Trade composition"
          value={summary?.tradeTableRows}
          trend={`${summary?.matchedTradeRows ?? 0} two-sided exchanges`}
          loading={loading}
        />
        <OpsMetric
          icon={<Archive size={16} />}
          label="Source bytes"
          value={
            summary ? formatBytes(summary.sourceBytes) : undefined
          }
          trend={`${summary?.inputRows ?? 0} source rows`}
          loading={loading}
        />
      </section>

      <CustomRecordBuilder
        running={running}
        onRun={(lines) =>
          runInput(
            new TextEncoder().encode(lines.join("\n")).buffer,
            "custom-records.log",
          )
        }
      />

      <section className="ingestion-operations-grid">
        <PipelineWorkflow
          progress={progress}
          running={running}
          stages={stages}
          status={status}
          summary={summary}
          instruments={manifest?.instruments ?? []}
          onSample={() => void loadSample()}
          onUpload={() => inputRef.current?.click()}
        />
        <QualityMonitor summary={summary} manifest={manifest} />
      </section>

      {(error || manifestError) && (
        <div className="ops-alert">
          <AlertTriangle size={16} />
          {error ?? manifestError}
        </div>
      )}

      <RecordExplorer
        manifest={manifest}
        revision={revision}
        index={recordIndex}
        uploadedRecords={uploaded?.records ?? null}
        loading={loading || indexLoading}
      />
    </div>
  );
}

function CustomRecordBuilder({
  running,
  onRun,
}: {
  running: boolean;
  onRun: (lines: string[]) => Promise<void>;
}) {
  const [instrument, setInstrument] = useState("MSFT");
  const [side, setSide] = useState("1");
  const [price, setPrice] = useState("433.70");
  const [quantity, setQuantity] = useState("10");
  const [currency, setCurrency] = useState("USD");
  const [unit, setUnit] = useState("SHARE");
  const [records, setRecords] = useState<string[]>([]);

  function makeRecord(
    values: {
      instrument: string;
      side: string;
      price: string;
      quantity: string;
      currency: string;
      unit: string;
    },
    index: number,
  ) {
    const instant = new Date(Date.now() + index);
    const iso = instant.toISOString();
    const envelope = iso.replace("T", " ").replace("Z", "");
    const fixTime = iso
      .replace(/[-:]/g, "")
      .replace("T", "-")
      .replace("Z", "");
    return (
      `${envelope} [CUSTOM] (INFO) : ` +
      "8=FIX.4.4|35=D|49=SAGA_CUSTOM|56=DEMO_VENUE|" +
      `52=${fixTime}|60=${fixTime}|11=CUSTOM-${instant.getTime()}-${index}|` +
      `55=${values.instrument.toUpperCase()}|54=${values.side}|` +
      `15=${values.currency.toUpperCase()}|44=${values.price}|` +
      `38=${values.quantity}|996=${values.unit.toUpperCase()}|`
    );
  }

  function addRecord() {
    if (!instrument.trim() || !price.trim() || !quantity.trim()) return;
    setRecords((current) => [
      ...current,
      makeRecord(
        { instrument, side, price, quantity, currency, unit },
        current.length,
      ),
    ]);
  }

  function randomize() {
    const symbols = ["AAPL", "MSFT", "EURUSD", "BTCUSD"];
    const generated = Array.from({ length: 12 }, (_, index) => {
      const symbol = symbols[index % symbols.length];
      const value = 50 + ((index * 7919) % 42_000) / 100;
      return makeRecord(
        {
          instrument: symbol,
          side: index % 2 ? "2" : "1",
          price: value.toFixed(symbol === "EURUSD" ? 4 : 2),
          quantity: String(1 + ((index * 17) % 75)),
          currency: "USD",
          unit: symbol.includes("USD") ? "UNIT" : "SHARE",
        },
        records.length + index,
      );
    });
    setRecords((current) => [...current, ...generated]);
  }

  return (
    <Card className="custom-record-card">
      <CardHeader>
        <div>
          <span className="section-kicker">Source-agnostic test bench</span>
          <CardTitle>Custom record staging</CardTitle>
          <CardDescription>
            Create typed FIX inputs or generate deterministic samples. Staged
            records use the same parse, deduplicate, instrument fan-out, Book,
            and discovery workflow as files.
          </CardDescription>
        </div>
        <Badge variant={records.length ? "warning" : "secondary"}>
          {records.length} staged
        </Badge>
      </CardHeader>
      <CardContent>
        <div className="custom-record-form">
          <label>
            Instrument
            <input
              value={instrument}
              onChange={(event) => setInstrument(event.target.value)}
            />
          </label>
          <label>
            Side
            <select
              value={side}
              onChange={(event) => setSide(event.target.value)}
            >
              <option value="1">BUY</option>
              <option value="2">SELL</option>
            </select>
          </label>
          <label>
            Price
            <input
              inputMode="decimal"
              value={price}
              onChange={(event) => setPrice(event.target.value)}
            />
          </label>
          <label>
            Quantity
            <input
              inputMode="decimal"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
            />
          </label>
          <label>
            Currency
            <input
              maxLength={3}
              value={currency}
              onChange={(event) => setCurrency(event.target.value)}
            />
          </label>
          <label>
            Quantity unit
            <input
              value={unit}
              onChange={(event) => setUnit(event.target.value)}
            />
          </label>
        </div>
        <div className="custom-record-actions">
          <Button variant="outline" onClick={addRecord} disabled={running}>
            <Plus size={15} />
            Add record
          </Button>
          <Button variant="secondary" onClick={randomize} disabled={running}>
            <Shuffle size={15} />
            Generate 12
          </Button>
          <Button
            onClick={() => void onRun(records)}
            disabled={running || !records.length}
          >
            <Database size={15} />
            Run staged Messages
          </Button>
          {records.length > 0 && (
            <Button
              variant="ghost"
              onClick={() => setRecords([])}
              disabled={running}
            >
              <X size={15} />
              Clear
            </Button>
          )}
          <span>
            Python `MessageRecorder.add_messages()` can persist the same
            custom list together with ZIP or text sources.
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

function PageHeader({
  uploaded,
  running,
  onRefresh,
  onUpload,
}: {
  uploaded: DemoDataset | null;
  running: boolean;
  onRefresh: () => void;
  onUpload: () => void;
}) {
  return (
    <div className="workspace-header">
      <div>
        <div className="workspace-breadcrumb">
          Operations <ChevronRight size={12} /> Ingestion
        </div>
        <h1>Data ingestion control center</h1>
        <p>
          Observe every pipeline stage, measure quality, and inspect
          normalized records without loading full book timelines.
        </p>
      </div>
      <div className="workspace-actions">
        <Badge variant={uploaded ? "warning" : "success"}>
          <span className="status-dot" />
          {uploaded ? "Browser capture" : "Disk dataset"}
        </Badge>
        {uploaded && (
          <Button variant="ghost" onClick={onRefresh}>
            <X size={15} />
            Close capture
          </Button>
        )}
        <Button variant="outline" onClick={onRefresh} disabled={running}>
          <RefreshCw size={15} />
          Refresh disk
        </Button>
        <Button onClick={onUpload} disabled={running}>
          <UploadCloud size={15} />
          Upload FIX source
        </Button>
      </div>
    </div>
  );
}

function PipelineWorkflow({
  progress,
  running,
  stages,
  status,
  summary,
  instruments,
  onSample,
  onUpload,
}: {
  progress: number;
  running: boolean;
  stages: PipelineStage[];
  status: string;
  summary?: DatasetSummary;
  instruments: InstrumentStatistics[];
  onSample: () => void;
  onUpload: () => void;
}) {
  const liveInstrumentTasks =
    stages.find((stage) => stage.id === "normalize")?.tasks ?? [];
  const instrumentTasks = liveInstrumentTasks.length
    ? liveInstrumentTasks
    : instruments.map((instrument) => ({
        instrument: instrument.symbol,
        records: instrument.messageRows,
        normalize: "done" as const,
        books: "done" as const,
        orders: "done" as const,
        executions: "done" as const,
        trades: "done" as const,
        bookRows: instrument.bookRows,
        orderRows: instrument.orderRows,
        executionRows: instrument.executionRows,
        tradeRows: instrument.tradeRows,
      }));
  const coreStages = stages.filter(
    (stage) =>
      stage.id !== "orders" &&
      stage.id !== "executions" &&
      stage.id !== "trades",
  );
  const discoveryStages = stages.filter(
    (stage) =>
      stage.id === "orders" ||
      stage.id === "executions" ||
      stage.id === "trades",
  );
  return (
    <Card className="workflow-card">
      <CardHeader>
        <div>
          <span className="section-kicker">Dynamic workflow</span>
          <CardTitle>Ingestion pipeline</CardTitle>
          <CardDescription>{status}</CardDescription>
        </div>
        <Badge variant={running ? "warning" : "success"}>
          {running ? "Running" : "Ready"}
        </Badge>
      </CardHeader>
      <CardContent>
        <Progress value={running ? progress : progress || 100} />
        <div className="workflow-nodes">
          {coreStages.map((stage, index) => (
            <div className="workflow-step-wrap" key={stage.id}>
              <div className={cn("workflow-step", stage.status)}>
                <span className="workflow-step-icon">
                  {stage.status === "done" ? (
                    <Check size={15} />
                  ) : (
                    index + 1
                  )}
                </span>
                <div>
                  <strong>{stage.label}</strong>
                  <small>{stage.detail}</small>
                </div>
                <span>{stage.status}</span>
              </div>
              {index < coreStages.length - 1 && (
                <span className={cn("workflow-line", stage.status)} />
              )}
            </div>
          ))}
        </div>
        <div className="discovery-flow">
          <div className="discovery-source">
            <span>BOOK PARQUET</span>
            <strong>{formatCompact(summary?.bookSnapshots ?? 0)}</strong>
            <small>read-back snapshots</small>
          </div>
          <div className="discovery-branch" aria-hidden="true">
            <i />
            <i />
            <span />
          </div>
          <div className="discovery-sinks">
            {discoveryStages.map((stage) => {
              const isOrder = stage.id === "orders";
              const isExecution = stage.id === "executions";
              const rows = isOrder
                ? summary?.orderTableRows
                : isExecution
                  ? summary?.executionTableRows
                  : summary?.tradeTableRows;
              const partitions = isOrder
                ? summary?.orderTablePartitions
                : isExecution
                  ? summary?.executionTablePartitions
                  : summary?.tradeTablePartitions;
              return (
                <div
                  className={cn("discovery-sink", stage.status)}
                  key={stage.id}
                >
                  <span className="discovery-sink-icon">
                    {isOrder ? (
                      <ListTree size={15} />
                    ) : (
                      isExecution ? (
                        <TableProperties size={15} />
                      ) : (
                        <Shuffle size={15} />
                      )
                    )}
                  </span>
                  <div>
                    <small>
                      {isOrder
                        ? "/order"
                        : isExecution
                          ? "/execution"
                          : "/trade"}
                    </small>
                    <strong>{stage.label}</strong>
                    <span>
                      {formatCompact(rows ?? 0)} rows /{" "}
                      {partitions ?? 0} partitions
                    </span>
                  </div>
                  <Badge
                    variant={
                      stage.status === "done" ? "success" : "secondary"
                    }
                  >
                    {stage.status}
                  </Badge>
                </div>
              );
            })}
          </div>
        </div>
        {instrumentTasks.length > 0 && (
          <div className="instrument-fanout">
            <div className="fanout-heading">
              <div>
                <span className="section-kicker">
                  Parallel instrument fan-out
                </span>
                <strong>
                  Parse once, route by instrument, normalize, replay Book,
                  then start Order, Execution, and Trade materialization in parallel
                </strong>
              </div>
              <Badge variant="secondary">
                {instrumentTasks.length} workers
              </Badge>
            </div>
            <div className="instrument-task-grid">
              {instrumentTasks.map((task) => (
                <div className="instrument-task" key={task.instrument}>
                  <div className="instrument-worker-identity">
                    <strong>{task.instrument}</strong>
                    <span>{formatCompact(task.records)} records</span>
                  </div>
                  <div className="instrument-worker-flow">
                    <TaskStatus
                      label="Normalize"
                      status={task.normalize}
                      count={task.records}
                    />
                    <span className="worker-arrow" aria-hidden="true" />
                    <TaskStatus
                      label="Book"
                      status={task.books}
                      count={task.bookRows}
                    />
                    <span className="worker-fork" aria-hidden="true" />
                    <div className="instrument-worker-sinks">
                      <TaskStatus
                        label="Order"
                        status={task.orders}
                        count={task.orderRows}
                      />
                      <TaskStatus
                        label="Execution"
                        status={task.executions}
                        count={task.executionRows}
                      />
                      <TaskStatus
                        label="Trade"
                        status={task.trades}
                        count={task.tradeRows}
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        <div className="workflow-actions">
          <Button variant="outline" onClick={onSample} disabled={running}>
            <Archive size={15} />
            Run bundled sample
          </Button>
          <Button variant="secondary" onClick={onUpload} disabled={running}>
            <UploadCloud size={15} />
            Choose ZIP or text log
          </Button>
          <span>
            ZIP and text processing is local. Persisted analytics are read from disk.
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

function TaskStatus({
  label,
  status,
  count,
}: {
  label: string;
  status: PipelineStage["status"];
  count: number;
}) {
  return (
    <span className={cn("instrument-task-status", status)}>
      <i>{status === "done" ? <Check size={10} /> : null}</i>
      {label}
      <small>
        {formatCompact(count)} rows / {status}
      </small>
    </span>
  );
}

function QualityMonitor({
  summary,
  manifest,
}: {
  summary?: DatasetSummary;
  manifest: DatasetManifest | null;
}) {
  const parseSuccess = summary
    ? (1 - summary.parseErrorRate) * 100
    : 0;
  const uniqueness = summary
    ? hashQualityTotals(summary).rate
    : 0;
  return (
    <Card className="quality-monitor-card">
      <CardHeader>
        <div>
          <span className="section-kicker">Quality monitoring</span>
          <CardTitle>Process health</CardTitle>
          <CardDescription>
            Live controls against the current persisted run.
          </CardDescription>
        </div>
        <Gauge size={20} />
      </CardHeader>
      <CardContent>
        <QualityBar label="Parse success" value={parseSuccess} />
        <QualityBar label="Hash uniqueness" value={uniqueness} />
        <div className="hash-quality-types">
          {(summary?.hashQualityByType ?? []).map((quality) => (
            <div key={quality.recordType}>
              <span>{quality.recordType}</span>
              <strong>{(quality.rate * 100).toFixed(2)}%</strong>
              <small>
                {numberFormat.format(quality.unique)} /{" "}
                {numberFormat.format(quality.records)}
              </small>
            </div>
          ))}
        </div>
        <QualityBar
          label="Partition coverage"
          value={
            summary?.instrumentCount
              ? Math.min(
                  100,
                  (summary.messagePartitions /
                    summary.instrumentCount) *
                    100,
                )
              : 0
          }
        />
        <div className="quality-stat-grid">
          <div>
            <span>Orders</span>
            <strong>{numberFormat.format(summary?.orderCount ?? 0)}</strong>
          </div>
          <div>
            <span>Executions</span>
            <strong>
              {numberFormat.format(summary?.executionCount ?? 0)}
            </strong>
          </div>
          <div>
            <span>Cancelled</span>
            <strong>
              {numberFormat.format(summary?.cancelledCount ?? 0)}
            </strong>
          </div>
          <div>
            <span>Last disk build</span>
            <strong>
              {manifest
                ? formatUtcDateTime(manifest.generatedAt)
                : "—"}
            </strong>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function QualityBar({ label, value }: { label: string; value: number }) {
  return (
    <div className="quality-bar">
      <div>
        <span>{label}</span>
        <strong>{value.toFixed(2)}%</strong>
      </div>
      <Progress value={value} />
    </div>
  );
}

function RecordExplorer({
  manifest,
  revision,
  index,
  uploadedRecords,
  loading,
}: {
  manifest: DatasetManifest | null;
  revision: number;
  index: RecordIndexEntry[];
  uploadedRecords: RecordPreview[] | null;
  loading: boolean;
}) {
  const pageCache = useRef(new Map<number, RecordPreview[]>());
  const [query, setQuery] = useState("");
  const [instrument, setInstrument] = useState("ALL");
  const [rtype, setRtype] = useState("ALL");
  const [state, setState] = useState("ALL");
  const [side, setSide] = useState("ALL");
  const [quality, setQuality] = useState("ALL");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [rows, setRows] = useState<RecordPreview[]>([]);
  const [rowLoading, setRowLoading] = useState(false);
  const [selected, setSelected] = useState<RecordPreview | null>(null);

  const activeIndex = useMemo(
    () =>
      uploadedRecords
        ? uploadedRecords.map<RecordIndexEntry>((record, offset) => ({
            hash: record.hash,
            xhash: record.xhash,
            unix: record.unix,
            time: record.time,
            instrument: record.instrument,
            symbol: record.symbol,
            rtype: record.rtype,
            state: record.state,
            side: record.side,
            senderSession: record.senderSession,
            targetSession: record.targetSession,
            account: record.account,
            user: record.user,
            errorCount: record.errorCount,
            page: Math.floor(offset / 100),
            index: offset % 100,
          }))
        : index,
    [index, uploadedRecords],
  );
  const instruments = uniqueOptions(
    activeIndex.map((record) => record.instrument),
  );
  const recordTypes = uniqueOptions(
    activeIndex.map((record) => record.rtype),
  );
  const states = uniqueOptions(activeIndex.map((record) => record.state));
  const sides = uniqueOptions(activeIndex.map((record) => record.side));
  const normalizedQuery = query.trim().toLowerCase();
  const filtered = useMemo(
    () =>
      activeIndex.filter((record) => {
        const searchable = [
          record.hash,
          record.xhash,
          record.instrument,
          record.symbol,
          record.senderSession,
          record.targetSession,
          record.account,
          record.user,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        return (
          (!normalizedQuery || searchable.includes(normalizedQuery)) &&
          (instrument === "ALL" ||
            record.instrument === instrument) &&
          (rtype === "ALL" || record.rtype === rtype) &&
          (state === "ALL" || record.state === state) &&
          (side === "ALL" || record.side === side) &&
          (quality === "ALL" ||
            (quality === "ERRORS"
              ? record.errorCount > 0
              : record.errorCount === 0))
        );
      }),
    [
      activeIndex,
      instrument,
      normalizedQuery,
      quality,
      rtype,
      side,
      state,
    ],
  );
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pageStart = (currentPage - 1) * pageSize;
  const visibleIndex = useMemo(
    () => filtered.slice(pageStart, pageStart + pageSize),
    [filtered, pageSize, pageStart],
  );

  useEffect(() => {
    setPage(1);
  }, [instrument, normalizedQuery, pageSize, quality, rtype, side, state]);

  useEffect(() => {
    pageCache.current.clear();
    setSelected(null);
  }, [manifest, revision, uploadedRecords]);

  useEffect(() => {
    if (uploadedRecords) {
      const byHash = new Map(
        uploadedRecords.map((record) => [record.hash, record]),
      );
      setRows(
        visibleIndex
          .map((entry) => byHash.get(entry.hash))
          .filter((record): record is RecordPreview => Boolean(record)),
      );
      return;
    }
    if (!manifest || !visibleIndex.length) {
      setRows([]);
      return;
    }
    const controller = new AbortController();
    const pages = [...new Set(visibleIndex.map((entry) => entry.page))];
    setRowLoading(true);
    Promise.all(
      pages.map(async (sourcePage) => {
        const cached = pageCache.current.get(sourcePage);
        if (cached) return;
        const result = await fetchRecordPage(
          manifest,
          sourcePage,
          revision,
          controller.signal,
        );
        pageCache.current.set(sourcePage, result.records);
      }),
    )
      .then(() => {
        setRows(
          visibleIndex
            .map((entry) =>
              pageCache.current.get(entry.page)?.[entry.index],
            )
            .filter((record): record is RecordPreview => Boolean(record)),
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setRowLoading(false);
      });
    return () => controller.abort();
  }, [manifest, revision, uploadedRecords, visibleIndex]);

  return (
    <Card className="record-explorer-card">
      <CardHeader>
        <div>
          <span className="section-kicker">Message operations</span>
          <CardTitle>Full record explorer</CardTitle>
          <CardDescription>
            Filter the lightweight index; detail pages are read from disk
            only when visible.
          </CardDescription>
        </div>
        <Badge variant="secondary">
          <FileSearch size={13} />
          {formatCompact(activeIndex.length)} indexed
        </Badge>
      </CardHeader>
      <CardContent>
        <div className="record-toolbar">
          <label className="search-control">
            <Search size={15} />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search hash, lifecycle, account, user…"
            />
          </label>
          <FilterSelect
            label="Instrument"
            value={instrument}
            options={instruments}
            onChange={setInstrument}
          />
          <FilterSelect
            label="Type"
            value={rtype}
            options={recordTypes}
            onChange={setRtype}
          />
          <FilterSelect
            label="State"
            value={state}
            options={states}
            onChange={setState}
          />
          <FilterSelect
            label="Side"
            value={side}
            options={sides}
            onChange={setSide}
          />
          <FilterSelect
            label="Quality"
            value={quality}
            options={["ALL", "CLEAN", "ERRORS"]}
            onChange={setQuality}
          />
          <Button
            variant="ghost"
            size="icon"
            aria-label="Reset filters"
            onClick={() => {
              setQuery("");
              setInstrument("ALL");
              setRtype("ALL");
              setState("ALL");
              setSide("ALL");
              setQuality("ALL");
            }}
          >
            <Filter size={15} />
          </Button>
        </div>

        <div className="record-workspace">
          <div className="record-table-shell">
            <table className="modern-table">
              <thead>
                <tr>
                  <th>Event time</th>
                  <th>Instrument</th>
                  <th>Record</th>
                  <th>State</th>
                  <th>Side</th>
                  <th>Price</th>
                  <th>Quantity</th>
                  <th>Quality</th>
                </tr>
              </thead>
              <tbody>
                {(loading || rowLoading) && !rows.length
                  ? Array.from({ length: 8 }, (_, index) => (
                      <tr key={index}>
                        <td colSpan={8}>
                          <Skeleton className="table-skeleton" />
                        </td>
                      </tr>
                    ))
                  : rows.map((record) => (
                      <tr
                        key={record.hash}
                        className={cn(
                          selected?.hash === record.hash && "selected",
                        )}
                        onClick={() => setSelected(record)}
                      >
                        <td>
                          <time>
                            {formatUtcTime(record.unix)}
                            <small>
                              {formatUtcDate(record.unix)}
                            </small>
                          </time>
                        </td>
                        <td>
                          <strong>{record.instrument ?? "—"}</strong>
                          <small>{record.mic}</small>
                        </td>
                        <td>
                          <Badge variant="secondary">
                            {record.rtype}
                          </Badge>
                        </td>
                        <td>{record.state}</td>
                        <td>
                          <SideBadge side={record.side} />
                        </td>
                        <td>
                          {formatPrice(record.px)}
                          <small>{record.ccy ?? ""}</small>
                        </td>
                        <td>
                          {formatPrice(record.qty)}
                          <small>{record.unit ?? ""}</small>
                        </td>
                        <td>
                          <Badge
                            variant={
                              record.errorCount ? "danger" : "success"
                            }
                          >
                            {record.errorCount
                              ? `${record.errorCount} errors`
                              : "Clean"}
                          </Badge>
                        </td>
                      </tr>
                    ))}
              </tbody>
            </table>
            {!loading && !filtered.length && (
              <div className="empty-table-state">
                <FileSearch size={24} />
                <strong>No matching records</strong>
                <span>Broaden or reset the active filters.</span>
              </div>
            )}
          </div>
          {selected && (
            <RecordDetail
              record={selected}
              onClose={() => setSelected(null)}
            />
          )}
        </div>

        <div className="table-pagination">
          <span>
            {filtered.length
              ? `${pageStart + 1}–${Math.min(
                  pageStart + pageSize,
                  filtered.length,
                )} of ${numberFormat.format(filtered.length)}`
              : "0 records"}
          </span>
          <label>
            Rows
            <select
              value={pageSize}
              onChange={(event) => setPageSize(Number(event.target.value))}
            >
              {[10, 25, 50].map((value) => (
                <option value={value} key={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <div>
            <Button
              variant="outline"
              size="sm"
              disabled={currentPage === 1}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
            >
              <ArrowLeft size={14} />
              Previous
            </Button>
            <span>
              Page {currentPage} / {pageCount}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={currentPage === pageCount}
              onClick={() =>
                setPage((value) => Math.min(pageCount, value + 1))
              }
            >
              Next
              <ArrowRight size={14} />
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function RecordDetail({
  record,
  onClose,
}: {
  record: RecordPreview;
  onClose: () => void;
}) {
  const errors = record.errors ?? [];
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [onClose]);
  return (
    <div
      className="record-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
    <aside
      className="record-detail-panel record-detail-modal"
      role="dialog"
      aria-modal="true"
      aria-label={`Record ${record.hash}`}
    >
      <div className="detail-panel-head">
        <div>
          <Badge variant="secondary">{record.rtype}</Badge>
          <h3>{record.instrument ?? record.symbol ?? "Unknown record"}</h3>
          <span>{record.state}</span>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          aria-label="Close record detail"
        >
          <X size={16} />
        </Button>
      </div>
      <div
        className={cn(
          "record-quality-reason",
          errors.length ? "error" : "clean",
        )}
      >
        <div>
          {errors.length ? (
            <AlertTriangle size={16} />
          ) : (
            <ShieldCheck size={16} />
          )}
          <strong>
            {errors.length
              ? `${errors.length} explicit parse error${
                  errors.length === 1 ? "" : "s"
                }`
              : "No structured parse errors"}
          </strong>
        </div>
        {errors.length ? (
          <ul>
            {errors.map((error, index) => (
              <li key={`${error.tag ?? "record"}-${index}`}>
                <span>
                  {error.tag === null ? "Record" : `FIX tag ${error.tag}`}
                </span>
                <strong>{error.reason}</strong>
              </li>
            ))}
          </ul>
        ) : (
          <p>
            All modeled fields parsed successfully. Raw FIX tags remain
            available in persisted Parquet for audit.
          </p>
        )}
      </div>
      <div className="detail-section">
        <span>Identity</span>
        <DetailField label="Observation hash" value={record.hash} mono />
        <DetailField label="Lifecycle hash" value={record.xhash} mono />
        <DetailField label="Version" value={String(record.version)} />
      </div>
      <div className="detail-section">
        <span>Time</span>
        <DetailField
          label="Event UTC"
          value={formatUtcDateTime(record.unix)}
        />
        <DetailField
          label="Recorded UTC"
          value={formatUtcDateTime(record.recordedTime)}
        />
        <DetailField
          label="Event Unix nanos"
          value={record.unix}
          mono
        />
      </div>
      <div className="detail-section two-column">
        <DetailField label="MIC" value={record.mic} />
        <DetailField
          label="FIX version"
          value={record.fixVersion ?? "—"}
        />
        <DetailField
          label="Sender session"
          value={record.senderSession ?? "—"}
        />
        <DetailField
          label="Target session"
          value={record.targetSession ?? "—"}
        />
        <DetailField label="Side" value={record.side ?? "—"} />
        <DetailField label="Account" value={record.account ?? "—"} />
        <DetailField label="User" value={record.user ?? "—"} />
        <DetailField label="TIF" value={record.tif ?? "—"} />
        <DetailField label="Category" value={record.category} />
      </div>
      <div className="detail-section two-column">
        <DetailField
          label="Price"
          value={`${formatPrice(record.px)} ${record.ccy ?? ""}`}
        />
        <DetailField
          label="Quantity"
          value={`${formatPrice(record.qty)} ${record.unit ?? ""}`}
        />
        <DetailField
          label="Source bytes"
          value={formatBytes(record.byteSize)}
        />
        <DetailField
          label="FIX tags / errors"
          value={`${record.tagCount} / ${record.errorCount}`}
        />
      </div>
    </aside>
    </div>
  );
}

function DetailField({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="detail-field">
      <span>{label}</span>
      <strong className={cn(mono && "mono")} title={value}>
        {value}
      </strong>
    </div>
  );
}

function FilterSelect({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="filter-control">
      <span>{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {options.map((option) => (
          <option value={option} key={option}>
            {option}
          </option>
        ))}
      </select>
    </label>
  );
}

function SideBadge({ side }: { side: string | null }) {
  if (!side) return <span>—</span>;
  const variant =
    side === "BUY" ? "bid" : side === "SELL" ? "ask" : "default";
  return <Badge variant={variant}>{side}</Badge>;
}

function OpsMetric({
  icon,
  label,
  value,
  trend,
  tone,
  loading,
}: {
  icon: React.ReactNode;
  label: string;
  value?: number | string;
  trend: string;
  tone?: "success" | "warning";
  loading: boolean;
}) {
  return (
    <Card className="ops-metric">
      <CardContent>
        <div>
          <span className="metric-icon">{icon}</span>
          <span>{label}</span>
        </div>
        {loading ? (
          <Skeleton className="metric-skeleton" />
        ) : (
          <strong>
            {typeof value === "number"
              ? numberFormat.format(value)
              : (value ?? "—")}
          </strong>
        )}
        <small className={tone}>{trend}</small>
      </CardContent>
    </Card>
  );
}

function uniqueOptions(values: Array<string | null>) {
  return [
    "ALL",
    ...[...new Set(values.filter((value): value is string => Boolean(value)))]
      .sort(),
  ];
}

function hashQualityTotals(summary?: DatasetSummary) {
  const values = summary?.hashQualityByType ?? [];
  const records = values.reduce(
    (total, quality) => total + quality.records,
    0,
  );
  const unique = values.reduce(
    (total, quality) => total + quality.unique,
    0,
  );
  return {
    rate: records ? (unique / records) * 100 : 0,
    duplicates: values.reduce(
      (total, quality) => total + quality.duplicates,
      0,
    ),
    types: values.length,
  };
}

function uploadedSummary(dataset: DemoDataset): DatasetSummary {
  return {
    inputRows: dataset.quality.inputRows,
    messageCount: dataset.messageCount,
    uniqueMessages: dataset.quality.uniqueMessages,
    duplicateMessages: dataset.quality.duplicateMessages,
    orderCount: dataset.orderCount,
    executionCount: dataset.executionCount,
    cancelledCount: dataset.records.filter(
      (record) => record.state === "CANCELLED",
    ).length,
    filledCount: dataset.records.filter(
      (record) => record.state === "FILLED",
    ).length,
    parseErrors: dataset.parseErrors,
    parseErrorRate: dataset.quality.parseErrorRate,
    sourceBytes: dataset.sourceBytes,
    messagePartitions: dataset.quality.messagePartitions,
    bookSnapshots: dataset.quality.bookSnapshots,
    orderTableRows: dataset.quality.orderTableRows,
    executionTableRows: dataset.quality.executionTableRows,
    tradeTableRows: dataset.quality.tradeTableRows,
    matchedTradeRows: dataset.quality.matchedTradeRows,
    orderTablePartitions: dataset.quality.orderTablePartitions,
    executionTablePartitions:
      dataset.quality.executionTablePartitions,
    tradeTablePartitions: dataset.quality.tradeTablePartitions,
    scheduledSnapshots: Object.values(dataset.snapshots)
      .flat()
      .filter((snapshot) => snapshot.sunix !== null).length,
    datePartitions: dataset.quality.datePartitions,
    instrumentCount: dataset.instruments.length,
    hashQualityByType: dataset.quality.hashQualityByType,
  };
}
