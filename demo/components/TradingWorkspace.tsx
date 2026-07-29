"use client";

import {
  Activity,
  BarChart3,
  BookOpen,
  CandlestickChart,
  ChevronRight,
  CirclePause,
  CirclePlay,
  Clock3,
  Database,
  Gauge,
  Globe2,
  Layers3,
  LineChart,
  Radio,
  RefreshCw,
  Search,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
  X,
  Zap,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useDiskManifest } from "@/hooks/use-disk-manifest";
import { buildBookCandles } from "@/lib/candles";
import { fetchInstrumentBook } from "@/lib/disk-data";
import type {
  BookExecution,
  BookLevel,
  BookOrder,
  BookSnapshot,
  InstrumentBook,
  InstrumentStatistics,
} from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  cn,
  formatCompact,
  formatPrice,
  formatUtcDate,
  formatUtcDateTime,
  formatUtcTime,
  instrumentQuantityUnit,
  instrumentQuoteCurrency,
} from "@/lib/utils";

const numberFormat = new Intl.NumberFormat("en-US");

export function TradingWorkspace() {
  const [revision, setRevision] = useState(() => Date.now());
  const { manifest, loading: manifestLoading, error: manifestError } =
    useDiskManifest(revision);
  const [instrument, setInstrument] = useState("");
  const [book, setBook] = useState<InstrumentBook | null>(null);
  const [bookLoading, setBookLoading] = useState(false);
  const [bookError, setBookError] = useState<string | null>(null);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);

  useEffect(() => {
    if (!manifest?.instruments.length) return;
    if (
      !instrument ||
      !manifest.instruments.some((item) => item.symbol === instrument)
    ) {
      setInstrument(manifest.instruments[0].symbol);
    }
  }, [instrument, manifest]);

  useEffect(() => {
    if (!manifest || !instrument) return;
    const controller = new AbortController();
    setBookLoading(true);
    setBookError(null);
    fetchInstrumentBook(manifest, instrument, revision, controller.signal)
      .then((nextBook) => {
        setBook(nextBook);
        setCursor(Math.max(0, nextBook.snapshots.length - 1));
        setPlaying(false);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setBookError(
            reason instanceof Error
              ? reason.message
              : "Unable to read the instrument book",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setBookLoading(false);
      });
    return () => controller.abort();
  }, [instrument, manifest, revision]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => setRevision(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, [autoRefresh]);

  const timeline = book?.snapshots ?? [];
  const safeCursor = Math.min(cursor, Math.max(0, timeline.length - 1));
  const snapshot = timeline[safeCursor];
  const statistics =
    book?.statistics ??
    manifest?.instruments.find((item) => item.symbol === instrument);

  useEffect(() => {
    if (!playing || timeline.length < 2) return;
    const timer = window.setInterval(() => {
      setCursor((current) => {
        if (current >= timeline.length - 1) {
          setPlaying(false);
          return current;
        }
        return current + 1;
      });
    }, 180);
    return () => window.clearInterval(timer);
  }, [playing, timeline.length]);

  function refreshAll() {
    setRevision(Date.now());
  }

  if (manifestLoading && !manifest) {
    return <TradingSkeleton />;
  }

  return (
    <div className="workspace-page trading-workspace">
      <div className="workspace-header">
        <div>
          <div className="workspace-breadcrumb">
            Markets <ChevronRight size={12} /> Trading
          </div>
          <h1>Market replay terminal</h1>
          <p>
            Inspect event-time liquidity, replay instrument books, and
            monitor trading and record quality from refreshable disk data.
          </p>
        </div>
        <div className="workspace-actions">
          <Badge variant="success">
            <span className="status-dot" />
            Disk live
          </Badge>
          <Button
            variant={autoRefresh ? "secondary" : "outline"}
            onClick={() => setAutoRefresh((value) => !value)}
          >
            <Radio size={15} />
            {autoRefresh ? "Auto 30s" : "Auto refresh"}
          </Button>
          <Button variant="outline" onClick={refreshAll}>
            <RefreshCw size={15} />
            Refresh all
          </Button>
        </div>
      </div>

      {(manifestError || bookError) && (
        <div className="ops-alert">
          <ShieldCheck size={16} />
          {manifestError ?? bookError}
        </div>
      )}

      <section className="trading-terminal-grid">
        <InstrumentRail
          instruments={manifest?.instruments ?? []}
          selected={instrument}
          onSelect={setInstrument}
        />

        <div className="trading-main">
          <MarketHeader
            instrument={instrument}
            snapshot={snapshot}
            statistics={statistics}
            loading={bookLoading}
          />

          <TradingKpis snapshot={snapshot} loading={bookLoading} />

          <div className="event-replay-stack">
            <MarketChartPanel
              timeline={timeline}
              cursor={safeCursor}
              playing={playing}
              onCursor={setCursor}
              onPlay={() => {
                if (safeCursor >= timeline.length - 1) setCursor(0);
                setPlaying((value) => !value);
              }}
              loading={bookLoading}
            />
            <BookSidePanels
              instrument={instrument}
              snapshot={snapshot}
              loading={bookLoading}
            />
          </div>
        </div>
      </section>

      <section className="trading-analysis-grid">
        <InstrumentAnalytics statistics={statistics} />
        <RecordOperations
          summary={manifest?.summary}
          generatedAt={manifest?.generatedAt}
        />
      </section>
    </div>
  );
}

function InstrumentRail({
  instruments,
  selected,
  onSelect,
}: {
  instruments: InstrumentStatistics[];
  selected: string;
  onSelect: (instrument: string) => void;
}) {
  const [query, setQuery] = useState("");
  const visible = instruments.filter((item) =>
    item.symbol.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <Card className="instrument-rail">
      <CardHeader>
        <div>
          <span className="section-kicker">Universe</span>
          <CardTitle>Instruments</CardTitle>
        </div>
        <Badge variant="secondary">{instruments.length}</Badge>
      </CardHeader>
      <CardContent>
        <label className="instrument-search">
          <Search size={14} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Find market"
          />
        </label>
        <div className="instrument-list">
          {visible.map((item) => (
            <button
              type="button"
              key={item.symbol}
              className={cn(item.symbol === selected && "active")}
              onClick={() => onSelect(item.symbol)}
            >
              <span className="instrument-avatar">
                {item.symbol.slice(0, 2)}
              </span>
              <span>
                <strong>{item.symbol}</strong>
                <small>{formatCompact(item.snapshotCount)} states</small>
              </span>
              <span className="instrument-activity">
                <i
                  style={{
                    width: `${Math.min(
                      100,
                      (item.executionEvents /
                        Math.max(1, item.snapshotCount)) *
                        800,
                    )}%`,
                  }}
                />
              </span>
            </button>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function MarketHeader({
  instrument,
  snapshot,
  statistics,
  loading,
}: {
  instrument: string;
  snapshot?: BookSnapshot;
  statistics?: InstrumentStatistics;
  loading: boolean;
}) {
  const bestBid =
    snapshot?.bids[0]?.px ?? snapshot?.bidLastBestPx;
  const bestAsk =
    snapshot?.asks[0]?.px ?? snapshot?.askLastBestPx;
  const state = marketState(snapshot);
  return (
    <Card className="market-command-bar">
      <CardContent>
        <div className="market-identity">
          <span className="instrument-avatar large">
            {instrument.slice(0, 2)}
          </span>
          <div>
            <span>Instrument</span>
            <strong>{instrument || "—"}</strong>
            <small>
              {statistics?.firstTime
                ? `${formatUtcDate(statistics.firstTime)} UTC coverage`
                : "Waiting for disk data"}
            </small>
          </div>
        </div>
        <div className="market-quote">
          {loading ? (
            <Skeleton className="quote-skeleton" />
          ) : (
            <>
              <strong>{formatPrice(snapshot?.midPx)}</strong>
              <span className={cn(state === "CROSSED" && "negative")}>
                {state === "CROSSED" ? (
                  <TrendingDown size={13} />
                ) : (
                  <TrendingUp size={13} />
                )}
                {state}
              </span>
            </>
          )}
        </div>
        <div className="market-bbo">
          <div>
            <span>Bid</span>
            <strong className="bid-text">{formatPrice(bestBid)}</strong>
          </div>
          <div>
            <span>Ask</span>
            <strong className="ask-text">{formatPrice(bestAsk)}</strong>
          </div>
        </div>
        <div className="market-clock">
          <Clock3 size={15} />
          <div>
            <span>
              {snapshot?.sunix ? "Scheduled state" : "Event state"}
            </span>
            <strong>
              {snapshot
                ? formatUtcTime(snapshot.unix)
                : "—"}
            </strong>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function TradingKpis({
  snapshot,
  loading,
}: {
  snapshot?: BookSnapshot;
  loading: boolean;
}) {
  const spread =
    snapshot?.spread === null || snapshot?.spread === undefined
      ? null
      : snapshot.spread;
  const values = [
    {
      label: "Spread",
      value: formatPrice(spread),
      detail:
        snapshot?.spread === null || snapshot?.spread === undefined
          ? "bid − ask"
          : snapshot.spread < 0
            ? "crossed market"
            : snapshot.spread === 0
              ? "locked market"
              : "ask above bid",
      icon: <Activity size={15} />,
    },
    {
      label: "Imbalance",
      value:
        snapshot?.imbalance === null ||
        snapshot?.imbalance === undefined
          ? "—"
          : `${(snapshot.imbalance * 100).toFixed(1)}%`,
      detail: "top-level pressure",
      icon: <Gauge size={15} />,
    },
    {
      label: "Bid depth",
      value: formatPrice(snapshot?.bidQty),
      detail: `${snapshot?.bidOrders ?? 0} live orders`,
      icon: <TrendingUp size={15} />,
      tone: "bid",
    },
    {
      label: "Ask depth",
      value: formatPrice(snapshot?.askQty),
      detail: `${snapshot?.askOrders ?? 0} live orders`,
      icon: <TrendingDown size={15} />,
      tone: "ask",
    },
    {
      label: "Executed events",
      value: numberFormat.format(
        (snapshot?.bidExecutions ?? 0) +
          (snapshot?.askExecutions ?? 0),
      ),
      detail: "at this event time",
      icon: <Zap size={15} />,
    },
    {
      label: "Book VWAP",
      value: formatPrice(snapshot?.vwap),
      detail: "quantity-weighted live sides",
      icon: <BarChart3 size={15} />,
    },
    {
      label: "Last exec mean",
      value: formatPrice(snapshot?.lastExecPx),
      detail: "mean of defined side prices",
      icon: <Activity size={15} />,
    },
  ];
  return (
    <div className="trading-kpi-grid">
      {values.map((item) => (
        <Card className={cn("trading-kpi", item.tone)} key={item.label}>
          <CardContent>
            <div>
              <span className="metric-icon">{item.icon}</span>
              <span>{item.label}</span>
            </div>
            {loading ? <Skeleton /> : <strong>{item.value}</strong>}
            <small>{item.detail}</small>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

type BookSideName = "bid" | "ask";

function BookSidePanels({
  instrument,
  snapshot,
  loading,
}: {
  instrument: string;
  snapshot?: BookSnapshot;
  loading: boolean;
}) {
  const [openSide, setOpenSide] = useState<BookSideName | null>(null);
  return (
    <>
      <div className="book-side-summary-grid">
        <BookSideSummary
          instrument={instrument}
          side="bid"
          snapshot={snapshot}
          loading={loading}
          onOpen={() => setOpenSide("bid")}
        />
        <BookSideSummary
          instrument={instrument}
          side="ask"
          snapshot={snapshot}
          loading={loading}
          onOpen={() => setOpenSide("ask")}
        />
      </div>
      {openSide && snapshot && (
        <BookSideModal
          instrument={instrument}
          side={openSide}
          snapshot={snapshot}
          onClose={() => setOpenSide(null)}
        />
      )}
    </>
  );
}

function BookSideSummary({
  instrument,
  side,
  snapshot,
  loading,
  onOpen,
}: {
  instrument: string;
  side: BookSideName;
  snapshot?: BookSnapshot;
  loading: boolean;
  onOpen: () => void;
}) {
  const levels = side === "bid" ? snapshot?.bids ?? [] : snapshot?.asks ?? [];
  const orders = side === "bid"
    ? snapshot?.bidOrders ?? 0
    : snapshot?.askOrders ?? 0;
  const executions = side === "bid"
    ? snapshot?.bidExecutions ?? 0
    : snapshot?.askExecutions ?? 0;
  const quantity = side === "bid" ? snapshot?.bidQty : snapshot?.askQty;
  const vwap = side === "bid" ? snapshot?.bidVwap : snapshot?.askVwap;
  const lastPx = side === "bid"
    ? snapshot?.bidLastPx
    : snapshot?.askLastPx;
  const currentBestPx = levels[0]?.px ?? null;
  const lastBestPx = side === "bid"
    ? snapshot?.bidLastBestPx
    : snapshot?.askLastBestPx;
  const effectiveBestPx = currentBestPx ?? lastBestPx;
  const expectedSide = side === "bid" ? "BUY" : "SELL";
  const sideOrders = (snapshot?.orderEvents ?? []).filter(
    (order) =>
      order.side === expectedSide || order.side === "BUY_SELL",
  );
  const sideExecutions = side === "bid"
    ? snapshot?.bidExecutionEvents ?? []
    : snapshot?.askExecutionEvents ?? [];
  const ccy = sideBookCurrency(snapshot, side, instrument);
  const lastExecCcy = sideLastExecutionCurrency(
    snapshot,
    side,
    instrument,
  );
  const unit = sideBookUnit(snapshot, side, instrument);
  const lastExecUnit = sideLastExecutionUnit(
    snapshot,
    side,
    instrument,
  );
  const indicative = levels.reduce(
    (total, level) => total + level.indicativeOrders,
    0,
  );
  const label = side === "bid" ? "Bid" : "Ask";
  return (
    <Card className={cn("book-side-summary", side)}>
      <CardHeader>
        <div>
          <span className="section-kicker">{label} liquidity</span>
          <CardTitle>{label} side</CardTitle>
          <CardDescription>
            Live depth and timestamp-local activity.
          </CardDescription>
        </div>
        <Badge variant={side}>{orders} live</Badge>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="side-summary-loading">
            <Skeleton />
            <Skeleton />
          </div>
        ) : (
          <>
            <div className="side-kpi-grid">
              <SideKpi
                label={`${currentBestPx === null ? "Last best" : "Best"} · ${ccy}`}
                value={formatPrice(effectiveBestPx)}
              />
              <SideKpi
                label={`Last best · ${ccy}`}
                value={formatPrice(lastBestPx)}
              />
              <SideKpi label={`Total · ${unit}`} value={formatPrice(quantity)} />
              <SideKpi label={`VWAP · ${ccy}`} value={formatPrice(vwap)} />
              <SideKpi
                label={`Last exec · ${lastExecCcy}`}
                value={formatPrice(lastPx)}
              />
              <SideKpi label="Levels" value={String(levels.length)} />
              <SideKpi label="Executions" value={String(executions)} />
              <SideKpi label="Indicative" value={String(indicative)} />
            </div>
            <div className="side-level-preview">
              <div className="side-level-head">
                <span>Price · {ccy}</span>
                <span>Quantity · {unit}</span>
                <span>Orders</span>
              </div>
              {levels.slice(0, 4).map((level, index) => (
                <div className="side-level-row" key={`${level.px}-${index}`}>
                  <strong>{formatPrice(level.px)}</strong>
                  <span>{formatPrice(level.qty)}</span>
                  <span>
                    {level.orders}
                    {level.indicative ? " · IND" : ""}
                  </span>
                </div>
              ))}
              {!levels.length && (
                <div className="side-level-empty">No live liquidity</div>
              )}
            </div>
            <div className="side-event-preview">
              <div>
                <span>Order events</span>
                <strong>{sideOrders.length}</strong>
                {sideOrders.slice(0, 2).map((order) => (
                  <small key={order.hash}>
                    {order.state} · {formatPrice(order.px)} {order.ccy ?? ccy}
                    {" / "}{formatPrice(order.qty)} {order.unit ?? unit}
                  </small>
                ))}
              </div>
              <div>
                <span>Executions</span>
                <strong>{sideExecutions.length}</strong>
                {sideExecutions.slice(0, 2).map((execution) => (
                  <small key={execution.hash}>
                    {execution.state} · {formatPrice(execution.px)}{" "}
                    {execution.ccy ?? ccy} / {formatPrice(execution.qty)}{" "}
                    {execution.unit ?? lastExecUnit}
                  </small>
                ))}
              </div>
            </div>
            <Button variant="outline" onClick={onOpen}>
              <BookOpen size={15} />
              Inspect {label.toLowerCase()} contents
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function SideKpi({
  label,
  value,
}: {
  label: string;
  value: string;
}) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function sideBookCurrency(
  snapshot: BookSnapshot | undefined,
  side: BookSideName,
  instrument: string,
) {
  const sideCurrency =
    side === "bid" ? snapshot?.bidCcy : snapshot?.askCcy;
  return (
    sideCurrency ??
    snapshot?.ccy ??
    instrumentQuoteCurrency(instrument) ??
    "—"
  );
}

function sideLastExecutionCurrency(
  snapshot: BookSnapshot | undefined,
  side: BookSideName,
  instrument: string,
) {
  const executionCurrency =
    side === "bid"
      ? snapshot?.bidLastCcy
      : snapshot?.askLastCcy;
  return (
    executionCurrency ??
    sideBookCurrency(snapshot, side, instrument)
  );
}

function sideBookUnit(
  snapshot: BookSnapshot | undefined,
  side: BookSideName,
  instrument: string,
) {
  const sideUnit =
    side === "bid" ? snapshot?.bidUnit : snapshot?.askUnit;
  return (
    sideUnit ??
    snapshot?.unit ??
    instrumentQuantityUnit(
      instrument,
      sideBookCurrency(snapshot, side, instrument),
    ) ??
    "QTY"
  );
}

function sideLastExecutionUnit(
  snapshot: BookSnapshot | undefined,
  side: BookSideName,
  instrument: string,
) {
  const executionUnit =
    side === "bid"
      ? snapshot?.bidLastUnit
      : snapshot?.askLastUnit;
  return executionUnit ?? sideBookUnit(snapshot, side, instrument);
}

function BookSideModal({
  instrument,
  side,
  snapshot,
  onClose,
}: {
  instrument: string;
  side: BookSideName;
  snapshot: BookSnapshot;
  onClose: () => void;
}) {
  const expectedSide = side === "bid" ? "BUY" : "SELL";
  const levels = side === "bid" ? snapshot.bids : snapshot.asks;
  const liveOrders = snapshot.liveOrders.filter(
    (order) =>
      order.side === expectedSide || order.side === "BUY_SELL",
  );
  const orderEvents = snapshot.orderEvents.filter(
    (order) =>
      order.side === expectedSide || order.side === "BUY_SELL",
  );
  const executions = side === "bid"
    ? snapshot.bidExecutionEvents
    : snapshot.askExecutionEvents;
  const rejectedOrderEvents = orderEvents.filter(
    (order) => Boolean(order.rejectReason),
  );
  const quantity = side === "bid" ? snapshot.bidQty : snapshot.askQty;
  const vwap = side === "bid" ? snapshot.bidVwap : snapshot.askVwap;
  const lastPx = side === "bid"
    ? snapshot.bidLastPx
    : snapshot.askLastPx;
  const currentBestPx = levels[0]?.px ?? null;
  const lastBestPx = side === "bid"
    ? snapshot.bidLastBestPx
    : snapshot.askLastBestPx;
  const effectiveBestPx = currentBestPx ?? lastBestPx;
  const label = side === "bid" ? "Bid" : "Ask";
  const ccy = sideBookCurrency(snapshot, side, instrument);
  const lastExecCcy = sideLastExecutionCurrency(
    snapshot,
    side,
    instrument,
  );
  const unit = sideBookUnit(snapshot, side, instrument);
  const lastExecUnit = sideLastExecutionUnit(
    snapshot,
    side,
    instrument,
  );

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return (
    <div
      className="book-side-modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className={cn("book-side-modal", side)}
        role="dialog"
        aria-modal="true"
        aria-label={`${instrument} ${label} side details`}
      >
        <header>
          <div>
            <span className="section-kicker">Book side inspection</span>
            <h2>
              {instrument} <span>{label}</span>
            </h2>
            <p>{formatUtcDateTime(snapshot.unix)}</p>
          </div>
          <Button
            size="icon"
            variant="outline"
            onClick={onClose}
            aria-label="Close side details"
          >
            <X size={17} />
          </Button>
        </header>

        <div className="side-modal-kpis">
          <SideKpi
            label={`${currentBestPx === null ? "Last best" : "Best"} · ${ccy}`}
            value={formatPrice(effectiveBestPx)}
          />
          <SideKpi
            label={`Last best · ${ccy}`}
            value={formatPrice(lastBestPx)}
          />
          <SideKpi label={`Total · ${unit}`} value={formatPrice(quantity)} />
          <SideKpi label={`VWAP · ${ccy}`} value={formatPrice(vwap)} />
          <SideKpi
            label={`Last exec · ${lastExecCcy}`}
            value={formatPrice(lastPx)}
          />
          <SideKpi label="Depth levels" value={String(levels.length)} />
          <SideKpi label="Live orders" value={String(liveOrders.length)} />
          <SideKpi label="Local executions" value={String(executions.length)} />
        </div>

        {rejectedOrderEvents.length > 0 && (
          <div className="book-rejection-summary" role="alert">
            <ShieldCheck size={16} />
            <div>
              <strong>
                {rejectedOrderEvents.length} rejected Order event
                {rejectedOrderEvents.length === 1 ? "" : "s"}
              </strong>
              {rejectedOrderEvents.map((order) => (
                <p key={order.hash}>
                  {order.orderId ?? order.clientId ?? order.hash.slice(0, 12)}
                  {" · "}
                  {order.rejectReason}
                </p>
              ))}
            </div>
          </div>
        )}

        <div className="side-modal-content">
          <SideDetailSection title="Price levels" count={levels.length}>
            <div className="side-detail-table levels">
              <div className="side-detail-table-head">
                <span>Price · {ccy}</span>
                <span>Quantity · {unit}</span>
                <span>Orders</span>
                <span>Liquidity</span>
              </div>
              {levels.map((level, index) => (
                <div key={`${level.px}-${index}`}>
                  <strong>{formatPrice(level.px)}</strong>
                  <span>{formatPrice(level.qty)}</span>
                  <span>{level.orders}</span>
                  <span>{level.indicative ? "Indicative" : "Firm"}</span>
                </div>
              ))}
            </div>
          </SideDetailSection>

          <SideDetailSection title="Live orders" count={liveOrders.length}>
            <div className="side-record-list">
              {liveOrders.map((order) => (
                <div key={order.hash}>
                  <span>
                    <strong>{formatPrice(order.px)}</strong>
                    <small>{formatPrice(order.qty)} {order.unit ?? unit}</small>
                  </span>
                  <span>
                    <strong>{order.state}</strong>
                    <small>v{order.version} · {order.tif ?? "TIF —"}</small>
                  </span>
                  <span>
                    <strong>{order.orderId ?? order.clientId ?? "No ID"}</strong>
                    <small>{order.indicative ? "Indicative" : "Firm"}</small>
                  </span>
                  <span>
                    <strong>{formatUtcTime(order.unix)}</strong>
                    <small>{order.mic} · {order.ccy ?? "—"}</small>
                  </span>
                </div>
              ))}
              {!liveOrders.length && <SideEmpty label="No live orders" />}
            </div>
          </SideDetailSection>

          <SideDetailSection title="Order events" count={orderEvents.length}>
            <div className="side-record-list">
              {orderEvents.map((order) => (
                <div key={order.hash}>
                  <span>
                    <strong>{formatPrice(order.px)}</strong>
                    <small>{formatPrice(order.qty)} {order.unit ?? unit}</small>
                  </span>
                  <span>
                    <strong>{order.state}</strong>
                    <small>{order.rejectReason ?? "Accepted event"}</small>
                  </span>
                  <span>
                    <strong>{order.orderId ?? order.clientId ?? "No ID"}</strong>
                    <small>{order.hash.slice(0, 12)}</small>
                  </span>
                  <span>
                    <strong>{formatUtcTime(order.unix)}</strong>
                    <small>{order.ccy ?? ccy} · event time</small>
                  </span>
                </div>
              ))}
              {!orderEvents.length && <SideEmpty label="No order events" />}
            </div>
          </SideDetailSection>

          <SideDetailSection title="Executions" count={executions.length}>
            <div className="side-record-list">
              {executions.map((execution) => (
                <div key={execution.hash}>
                  <span>
                    <strong>{formatPrice(execution.px)}</strong>
                    <small>
                      {formatPrice(execution.qty)}{" "}
                      {execution.unit ?? lastExecUnit}
                    </small>
                  </span>
                  <span>
                    <strong>{execution.state}</strong>
                    <small>{execution.orderHashes.length} order links</small>
                  </span>
                  <span>
                    <strong>{execution.hash.slice(0, 12)}</strong>
                    <small>{execution.mic} · {execution.ccy ?? ccy}</small>
                  </span>
                  <span>
                    <strong>{formatUtcTime(execution.unix)}</strong>
                    <small>event time</small>
                  </span>
                </div>
              ))}
              {!executions.length && <SideEmpty label="No executions" />}
            </div>
          </SideDetailSection>
        </div>
      </section>
    </div>
  );
}

function SideDetailSection({
  title,
  count,
  children,
}: {
  title: string;
  count: number;
  children: React.ReactNode;
}) {
  return (
    <section className="side-detail-section">
      <header>
        <strong>{title}</strong>
        <Badge variant="secondary">{count}</Badge>
      </header>
      {children}
    </section>
  );
}

function SideEmpty({ label }: { label: string }) {
  return <div className="side-detail-empty">{label}</div>;
}

function OrderBookPanel({
  instrument,
  snapshot,
  loading,
}: {
  instrument: string;
  snapshot?: BookSnapshot;
  loading: boolean;
}) {
  const [selectedOrderHash, setSelectedOrderHash] = useState<string | null>(
    null,
  );
  const bids = snapshot?.bids.slice(0, 10) ?? [];
  const asks = snapshot?.asks.slice(0, 10) ?? [];
  const liveOrders = snapshot?.liveOrders ?? [];
  useEffect(() => {
    setSelectedOrderHash((current) =>
      current && liveOrders.some((order) => order.hash === current)
        ? current
        : (liveOrders[0]?.hash ?? null),
    );
  }, [snapshot?.unix]);
  const maxQty = Math.max(
    1,
    ...bids.map((level) => level.qty ?? 0),
    ...asks.map((level) => level.qty ?? 0),
  );
  return (
    <Card className="orderbook-panel">
      <CardHeader>
        <div>
          <span className="section-kicker">Live depth</span>
          <CardTitle>{instrument} order book</CardTitle>
          <CardDescription>
            Active limits only; executions belong to the current timestamp.
          </CardDescription>
        </div>
        <Badge variant="success">
          <span className="status-dot" />
          Replay
        </Badge>
      </CardHeader>
      <CardContent>
        <div className="ladder-columns">
          <span>Orders</span>
          <span>Liquidity</span>
          <span>Size</span>
          <span>Price</span>
        </div>
        {loading ? (
          <div className="ladder-loading">
            {Array.from({ length: 12 }).map((_, index) => (
              <Skeleton key={index} />
            ))}
          </div>
        ) : (
          <>
            <div className="book-levels asks">
              {[...asks].reverse().map((level, index) => (
                <Level
                  key={`ask-${level.px}-${index}`}
                  level={level}
                  maxQty={maxQty}
                  side="ask"
                  selectedOrderHash={selectedOrderHash}
                  onSelectOrder={setSelectedOrderHash}
                />
              ))}
            </div>
            <div className="spread-divider">
              <span />
              <strong>
                {snapshot?.spread === null ||
                snapshot?.spread === undefined
                  ? "One-sided market"
                  : snapshot.spread < 0
                    ? `${formatPrice(Math.abs(snapshot.spread))} crossed`
                    : `${formatPrice(snapshot.spread)} ask − bid`}
              </strong>
              <span />
            </div>
            <div className="book-levels bids">
              {bids.map((level, index) => (
                <Level
                  key={`bid-${level.px}-${index}`}
                  level={level}
                  maxQty={maxQty}
                  side="bid"
                  selectedOrderHash={selectedOrderHash}
                  onSelectOrder={setSelectedOrderHash}
                />
              ))}
            </div>
            {!bids.length && !asks.length && (
              <div className="empty-book">No active orders at this state.</div>
            )}
            <OrderInspector
              orders={liveOrders}
              orderEvents={snapshot?.orderEvents ?? []}
              selectedHash={selectedOrderHash}
              onSelect={setSelectedOrderHash}
            />
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Level({
  level,
  maxQty,
  side,
  selectedOrderHash,
  onSelectOrder,
}: {
  level: BookLevel;
  maxQty: number;
  side: "bid" | "ask";
  selectedOrderHash: string | null;
  onSelectOrder: (hash: string) => void;
}) {
  const selected = level.orderHashes.includes(selectedOrderHash ?? "");
  return (
    <button
      type="button"
      className={cn("book-level", side, selected && "selected")}
      onClick={() => {
        if (level.orderHashes[0]) onSelectOrder(level.orderHashes[0]);
      }}
      aria-pressed={selected}
      title="Inspect orders at this price"
    >
      <span
        className="level-depth"
        style={{
          width: `${
            level.qty === null
              ? 3
              : Math.max(3, (level.qty / maxQty) * 100)
          }%`,
        }}
      />
      <span>{level.orders}</span>
      <span
        className={cn(
          "liquidity-kind",
          level.indicative && "indicative",
        )}
        title={`${level.indicativeOrders} of ${level.orders} orders are indicative`}
      >
        {level.indicative
          ? level.indicativeOrders === level.orders
            ? "Indicative"
            : `${level.indicativeOrders} ind.`
          : "Firm"}
      </span>
      <span>{formatPrice(level.qty)}</span>
      <strong>{formatPrice(level.px)}</strong>
    </button>
  );
}

function OrderInspector({
  orders,
  orderEvents,
  selectedHash,
  onSelect,
}: {
  orders: BookOrder[];
  orderEvents: BookOrder[];
  selectedHash: string | null;
  onSelect: (hash: string) => void;
}) {
  const selected =
    orders.find((order) => order.hash === selectedHash) ?? orders[0];
  if (!orders.length) return null;
  const fields: [string, string][] = selected
    ? [
        ["Lifecycle", selected.xhash],
        ["Observation", selected.hash],
        ["Order ID", selected.orderId ?? "-"],
        ["Client ID", selected.clientId ?? "—"],
        ["Venue ID", selected.venueId ?? "—"],
        ["State", selected.state],
        ["Reject reason", selected.rejectReason ?? "-"],
        ["Side", selected.side ?? "—"],
        ["Price", formatPrice(selected.px)],
        ["Quantity", formatPrice(selected.qty)],
        ["Quantity unit", selected.unit ?? "—"],
        ["Hidden", formatPrice(selected.hiddenQty)],
        ["Currency", selected.ccy ?? "—"],
        ["Time in force", selected.tif ?? "—"],
        ["Version", String(selected.version)],
        ["Event UTC", formatUtcDateTime(selected.unix)],
        ["Created UTC", formatUtcDateTime(selected.cunix)],
        ["Previous UTC", formatUtcDateTime(selected.punix)],
        ["Expiry UTC", formatUtcDateTime(selected.eunix)],
        ["Snapshot UTC", formatUtcDateTime(selected.sunix)],
        ["Recorded UTC", formatUtcDateTime(selected.runix)],
        ["MIC", selected.mic],
        ["Account", selected.account ?? "—"],
        ["User", selected.user ?? "—"],
        ["Session route", [
          selected.senderSession,
          selected.targetSession,
        ].filter(Boolean).join(" → ") || "—"],
        [
          "Executions",
          selected.executionHashes.length
            ? selected.executionHashes.join(", ")
            : "—",
        ],
      ]
    : [];
  return (
    <section className="order-inspector">
      <div className="order-inspector-heading">
        <div>
          <span className="section-kicker">Persisted full schema</span>
          <strong>Live order details</strong>
        </div>
        <span>
          {orders.length} live · {orderEvents.length} events at this instant
        </span>
      </div>
      <div className="order-tabs" role="tablist" aria-label="Live orders">
        {orders.map((order, index) => (
          <button
            type="button"
            role="tab"
            aria-selected={order.hash === selected?.hash}
            className={cn(order.hash === selected?.hash && "active")}
            key={order.hash}
            onClick={() => onSelect(order.hash)}
          >
            {order.side ?? "?"} {index + 1}
            {order.indicative ? " · IND" : ""}
          </button>
        ))}
      </div>
      {selected && (
        <div className="order-detail-grid">
          {fields.map(([label, value]) => (
            <div key={label}>
              <span>{label}</span>
              <strong title={value}>{value}</strong>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function MarketChartPanel({
  timeline,
  cursor,
  playing,
  onCursor,
  onPlay,
  loading,
}: {
  timeline: BookSnapshot[];
  cursor: number;
  playing: boolean;
  onCursor: (value: number) => void;
  onPlay: () => void;
  loading: boolean;
}) {
  const current = timeline[cursor];
  const [chartMode, setChartMode] = useState<"candles" | "bbo">(
    "candles",
  );
  const [asianMode, setAsianMode] = useState(false);

  useEffect(() => {
    setAsianMode(
      window.localStorage.getItem("saga-candle-palette") === "asian",
    );
  }, []);

  function toggleAsianMode() {
    setAsianMode((value) => {
      const next = !value;
      window.localStorage.setItem(
        "saga-candle-palette",
        next ? "asian" : "standard",
      );
      return next;
    });
  }

  return (
    <Card className="market-chart-panel">
      <CardHeader>
        <div>
          <span className="section-kicker">Event-time replay</span>
          <CardTitle>Price & liquidity</CardTitle>
          <CardDescription>
            Best bid, ask, mid, and depth imbalance.
          </CardDescription>
        </div>
        <div className="chart-header-actions">
          <div className="chart-mode-tabs" aria-label="Price chart mode">
            <button
              type="button"
              className={cn(chartMode === "candles" && "active")}
              onClick={() => setChartMode("candles")}
              aria-pressed={chartMode === "candles"}
            >
              <CandlestickChart size={13} />
              Candles
            </button>
            <button
              type="button"
              className={cn(chartMode === "bbo" && "active")}
              onClick={() => setChartMode("bbo")}
              aria-pressed={chartMode === "bbo"}
            >
              <LineChart size={13} />
              BBO
            </button>
          </div>
          {chartMode === "candles" && (
            <Button
              size="sm"
              variant={asianMode ? "secondary" : "outline"}
              onClick={toggleAsianMode}
              aria-pressed={asianMode}
              title="Swap positive and negative candle colors"
            >
              <Globe2 size={13} />
              Asian mode
            </Button>
          )}
          <Badge variant="secondary">
            {timeline.length
              ? `${cursor + 1} / ${numberFormat.format(timeline.length)}`
              : "No states"}
          </Badge>
        </div>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="chart-skeleton" />
        ) : chartMode === "candles" ? (
          <CandleChart
            timeline={timeline}
            cursor={cursor}
            asianMode={asianMode}
          />
        ) : (
          <TradingChart timeline={timeline} cursor={cursor} />
        )}
        <div className="replay-scrubber">
          <Button
            size="icon"
            variant={playing ? "secondary" : "default"}
            onClick={onPlay}
            disabled={timeline.length < 2}
            aria-label={playing ? "Pause replay" : "Play replay"}
          >
            {playing ? <CirclePause size={17} /> : <CirclePlay size={17} />}
          </Button>
          <div>
            <input
              type="range"
              min={0}
              max={Math.max(0, timeline.length - 1)}
              value={cursor}
              onChange={(event) => onCursor(Number(event.target.value))}
              aria-label="Book state"
            />
            <span>
              <small>
                {timeline[0]
                  ? formatUtcTime(timeline[0].unix)
                  : "—"}
              </small>
              <strong>
                {current
                  ? formatUtcDateTime(current.unix)
                  : "No state"}
              </strong>
              <small>
                {timeline.at(-1)
                  ? formatUtcTime(timeline.at(-1)!.unix)
                  : "—"}
              </small>
            </span>
          </div>
        </div>
        {chartMode === "candles" ? (
          <div
            className={cn(
              "chart-legend candle-legend",
              asianMode && "asian",
            )}
          >
            <span className="candle-up"><i /> Increase</span>
            <span className="candle-down"><i /> Decrease</span>
            <span><CandlestickChart size={13} /> Book reference OHLC</span>
            <span>
              {asianMode
                ? "Asian palette · red positive"
                : "Standard palette · green positive"}
            </span>
          </div>
        ) : (
          <div className="chart-legend">
            <span className="bid"><i /> Best bid</span>
            <span className="mid"><i /> Reference</span>
            <span className="ask"><i /> Best ask</span>
            <span><BarChart3 size={13} /> Imbalance</span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function CandleChart({
  timeline,
  cursor,
  asianMode,
}: {
  timeline: BookSnapshot[];
  cursor: number;
  asianMode: boolean;
}) {
  const candles = useMemo(
    () => buildBookCandles(timeline),
    [timeline],
  );
  const prices = candles.flatMap((candle) => [
    candle.high,
    candle.low,
  ]);
  const rawMin = prices.length ? Math.min(...prices) : 0;
  const rawMax = prices.length ? Math.max(...prices) : 1;
  const padding = Math.max(
    Number.EPSILON,
    (rawMax - rawMin) * 0.08,
  );
  const min = rawMin - padding;
  const max = rawMax + padding;
  const range = Math.max(Number.EPSILON, max - min);
  const y = (price: number) => 92 - ((price - min) / range) * 82;
  const bodyWidth = Math.max(
    0.55,
    Math.min(2.2, 72 / Math.max(1, candles.length)),
  );
  const directActiveIndex = candles.findIndex(
    (candle) =>
      cursor >= candle.startIndex && cursor <= candle.endIndex,
  );
  const previousActiveIndex = candles.findLastIndex(
    (candle) => candle.endIndex <= cursor,
  );
  const activeIndex = directActiveIndex >= 0
    ? directActiveIndex
    : previousActiveIndex >= 0
      ? previousActiveIndex
      : candles.length
        ? 0
        : -1;
  const activeCandle = activeIndex >= 0
    ? candles[activeIndex]
    : undefined;

  return (
    <div className="candle-chart-shell">
      <div className="candle-readout">
        {activeCandle ? (
          <>
            <span>O <strong>{formatPrice(activeCandle.open)}</strong></span>
            <span>H <strong>{formatPrice(activeCandle.high)}</strong></span>
            <span>L <strong>{formatPrice(activeCandle.low)}</strong></span>
            <span>C <strong>{formatPrice(activeCandle.close)}</strong></span>
            <span>{activeCandle.observations} states</span>
          </>
        ) : (
          <span>No priced Book states</span>
        )}
      </div>
      <svg
        className={cn(
          "trading-chart candlestick-chart",
          asianMode && "asian",
        )}
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        role="img"
        aria-label={`Book reference price candlesticks using ${asianMode ? "Asian" : "standard"} colors`}
      >
        {[20, 40, 60, 80].map((gridY) => (
          <line
            key={gridY}
            x1="0"
            y1={gridY}
            x2="100"
            y2={gridY}
            className="chart-gridline"
          />
        ))}
        {candles.map((candle, index) => {
          const x = ((index + 0.5) / candles.length) * 100;
          const increasing = candle.close > candle.open;
          const decreasing = candle.close < candle.open;
          const className = increasing
            ? "up"
            : decreasing
              ? "down"
              : "flat";
          const bodyTop = y(Math.max(candle.open, candle.close));
          const bodyBottom = y(Math.min(candle.open, candle.close));
          return (
            <g
              key={`${candle.startUnix}-${index}`}
              className={cn(
                "candle",
                className,
                index === activeIndex && "active",
              )}
            >
              <title>
                {`O ${formatPrice(candle.open)} H ${formatPrice(candle.high)} L ${formatPrice(candle.low)} C ${formatPrice(candle.close)}`}
              </title>
              <line
                x1={x}
                x2={x}
                y1={y(candle.high)}
                y2={y(candle.low)}
                className="candle-wick"
              />
              <rect
                x={x - bodyWidth / 2}
                y={bodyTop}
                width={bodyWidth}
                height={Math.max(0.8, bodyBottom - bodyTop)}
                className="candle-body"
              />
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function ExecutionPanels({
  bids,
  asks,
}: {
  bids: BookExecution[];
  asks: BookExecution[];
}) {
  return (
    <section className="execution-tape">
      <div className="execution-tape-heading">
        <div>
          <span className="section-kicker">Timestamp-local tape</span>
          <strong>Executions at this replay state</strong>
        </div>
        <Badge variant="secondary">{bids.length + asks.length}</Badge>
      </div>
      <div className="execution-side-grid">
        <ExecutionSide title="Bid executions" side="bid" values={bids} />
        <ExecutionSide title="Ask executions" side="ask" values={asks} />
      </div>
    </section>
  );
}

function ExecutionSide({
  title,
  side,
  values,
}: {
  title: string;
  side: "bid" | "ask";
  values: BookExecution[];
}) {
  return (
    <div className={cn("execution-side", side)}>
      <div className="execution-side-heading">
        <strong>{title}</strong>
        <span>{values.length}</span>
      </div>
      <div className="execution-list">
        {values.length ? (
          values.map((execution) => (
            <div className="execution-row" key={execution.hash}>
              <span>
                <strong>{formatPrice(execution.px)}</strong>
                <small>
                  {formatPrice(execution.qty)} {execution.unit ?? "QTY"} ·{" "}
                  {execution.ccy ??
                    instrumentQuoteCurrency(execution.instrument) ??
                    "—"}
                </small>
              </span>
              <span>
                <strong>{execution.state}</strong>
                <small>
                  {formatUtcTime(execution.unix)}
                </small>
              </span>
              <span>
                <strong title={execution.hash}>
                  {execution.hash.slice(0, 12)}
                </strong>
                <small>
                  {execution.orderHashes.length
                    ? `${execution.orderHashes.length} order link`
                    : "unlinked"}
                </small>
              </span>
            </div>
          ))
        ) : (
          <div className="execution-empty">No executions on this side.</div>
        )}
      </div>
    </div>
  );
}

function TradingChart({
  timeline,
  cursor,
}: {
  timeline: BookSnapshot[];
  cursor: number;
}) {
  const sampled = useMemo(() => {
    if (!timeline.length) return [];
    const step = Math.max(1, Math.ceil(timeline.length / 120));
    const points = timeline.filter((_, index) => index % step === 0);
    const current = timeline[cursor];
    if (current && !points.includes(current)) points.push(current);
    return points.sort((a, b) => Number(BigInt(a.unix) - BigInt(b.unix)));
  }, [cursor, timeline]);
  const prices = sampled
    .flatMap((item) => [item.bids[0]?.px, item.asks[0]?.px])
    .filter((value): value is number => value !== undefined);
  const min = prices.length ? Math.min(...prices) : 0;
  const max = prices.length ? Math.max(...prices) : 1;
  const range = Math.max(Number.EPSILON, max - min);
  const points = (side: "bids" | "asks") =>
    sampled
      .map((item, index) => {
        const price = item[side][0]?.px;
        if (price === undefined) return null;
        const x = (index / Math.max(1, sampled.length - 1)) * 100;
        const y = 84 - ((price - min) / range) * 70;
        return `${x},${y}`;
      })
      .filter(Boolean)
      .join(" ");
  const midPoints = sampled
    .map((item, index) => {
      if (item.midPx === null || (item.spread ?? 0) < 0) return null;
      const x = (index / Math.max(1, sampled.length - 1)) * 100;
      const y = 84 - ((item.midPx - min) / range) * 70;
      return `${x},${y}`;
    })
    .filter(Boolean)
    .join(" ");
  const marker =
    (cursor / Math.max(1, timeline.length - 1)) * 100;
  return (
    <svg
      className="trading-chart"
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      role="img"
      aria-label="Best bid and ask over event time"
    >
      {[20, 40, 60, 80].map((y) => (
        <line
          key={y}
          x1="0"
          y1={y}
          x2="100"
          y2={y}
          className="chart-gridline"
        />
      ))}
      {sampled.map((item, index) => {
        const x = (index / Math.max(1, sampled.length - 1)) * 100;
        const imbalance = item.imbalance ?? 0;
        return (
          <rect
            key={`${item.unix}-${index}`}
            x={x}
            y={imbalance >= 0 ? 95 - imbalance * 10 : 95}
            width={Math.max(0.35, 100 / Math.max(1, sampled.length) - 0.15)}
            height={Math.abs(imbalance) * 10}
            className={imbalance >= 0 ? "chart-bid-bar" : "chart-ask-bar"}
          />
        );
      })}
      <polyline points={points("bids")} className="chart-bid-line" />
      <polyline points={midPoints} className="chart-mid-line" />
      <polyline points={points("asks")} className="chart-ask-line" />
      <line
        x1={marker}
        x2={marker}
        y1="5"
        y2="97"
        className="chart-cursor"
      />
    </svg>
  );
}

function InstrumentAnalytics({
  statistics,
}: {
  statistics?: InstrumentStatistics;
}) {
  const cards = [
    ["Total snapshots", statistics?.snapshotCount],
    ["Event snapshots", statistics?.eventSnapshots],
    ["Scheduled states", statistics?.scheduledSnapshots],
    ["Execution events", statistics?.executionEvents],
    ["Crossed states", statistics?.crossedSnapshots],
    ["Average spread", formatPrice(statistics?.averageSpread)],
    ["Peak bid orders", statistics?.maxBidOrders],
    ["Peak ask orders", statistics?.maxAskOrders],
  ];
  return (
    <Card className="analytics-card">
      <CardHeader>
        <div>
          <span className="section-kicker">Instrument statistics</span>
          <CardTitle>Replay diagnostics</CardTitle>
          <CardDescription>
            Coverage, market structure, and reconstruction behavior.
          </CardDescription>
        </div>
        <BarChart3 size={20} />
      </CardHeader>
      <CardContent>
        <div className="analytics-stat-grid">
          {cards.map(([label, value]) => (
            <div key={String(label)}>
              <span>{label}</span>
              <strong>
                {typeof value === "number"
                  ? numberFormat.format(value)
                  : (value ?? "—")}
              </strong>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function RecordOperations({
  summary,
  generatedAt,
}: {
  summary:
    | {
        messageCount: number;
        orderCount: number;
        executionCount: number;
        cancelledCount: number;
        filledCount: number;
        parseErrorRate: number;
        duplicateMessages: number;
        messagePartitions: number;
      }
    | undefined;
  generatedAt?: string;
}) {
  const quality = summary
    ? Math.max(0, (1 - summary.parseErrorRate) * 100)
    : 0;
  return (
    <Card className="record-operations-card">
      <CardHeader>
        <div>
          <span className="section-kicker">Business & records</span>
          <CardTitle>Control plane</CardTitle>
          <CardDescription>
            Global lifecycle and ingestion quality indicators.
          </CardDescription>
        </div>
        <Database size={20} />
      </CardHeader>
      <CardContent>
        <div className="business-monitor">
          <div className="quality-ring" style={{ "--quality": quality } as React.CSSProperties}>
            <strong>{quality.toFixed(1)}%</strong>
            <span>parse quality</span>
          </div>
          <div className="business-stats">
            <BusinessStat label="Messages" value={summary?.messageCount} />
            <BusinessStat label="Orders" value={summary?.orderCount} />
            <BusinessStat
              label="Executions"
              value={summary?.executionCount}
            />
            <BusinessStat
              label="Cancelled"
              value={summary?.cancelledCount}
            />
            <BusinessStat label="Filled" value={summary?.filledCount} />
            <BusinessStat
              label="Duplicates"
              value={summary?.duplicateMessages}
            />
          </div>
        </div>
        <div className="disk-freshness">
          <span>
            <Layers3 size={14} />
            {summary?.messagePartitions ?? 0} persisted partitions
          </span>
          <span>
            <Clock3 size={14} />
            Built {formatUtcDateTime(generatedAt)}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

function BusinessStat({
  label,
  value,
}: {
  label: string;
  value?: number;
}) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value === undefined ? "—" : formatCompact(value)}</strong>
    </div>
  );
}

function TradingSkeleton() {
  return (
    <div className="workspace-page">
      <div className="workspace-header">
        <div>
          <Skeleton className="title-skeleton" />
          <Skeleton className="copy-skeleton" />
        </div>
      </div>
      <div className="trading-loading-grid">
        <Skeleton />
        <Skeleton />
      </div>
    </div>
  );
}

function marketState(snapshot?: BookSnapshot) {
  const bid = snapshot?.bids[0]?.px;
  const ask = snapshot?.asks[0]?.px;
  if (bid === undefined && ask === undefined) return "EMPTY";
  if (bid === undefined) return "ASK ONLY";
  if (ask === undefined) return "BID ONLY";
  if ((snapshot?.spread ?? 0) < 0) return "CROSSED";
  return "TWO SIDED";
}
