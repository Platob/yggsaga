"use client";

import {
  ArrowDownLeft,
  ArrowUpRight,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fetchTrades } from "@/lib/disk-data";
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
import { Skeleton } from "@/components/ui/skeleton";
import type {
  BookExecution,
  TradeDataset,
  TradeRecord,
} from "@/lib/types";
import {
  cn,
  formatCompact,
  formatPrice,
  formatUtcDateTime,
  instrumentQuoteCurrency,
} from "@/lib/utils";

export function TradeWorkspace() {
  const [revision, setRevision] = useState(() => Date.now());
  const { manifest, loading: manifestLoading, error: manifestError } =
    useDiskManifest(revision);
  const [dataset, setDataset] = useState<TradeDataset | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [instrument, setInstrument] = useState("ALL");
  const [mode, setMode] = useState<"all" | "matched" | "one-sided">("all");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<TradeRecord | null>(null);

  useEffect(() => {
    if (!manifest) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchTrades(manifest, revision, controller.signal)
      .then(setDataset)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            reason instanceof Error
              ? reason.message
              : "Unable to read Trade Parquet resources",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [manifest, revision]);

  const trades = dataset?.trades ?? [];
  const instruments = useMemo(
    () => [...new Set(trades.map((trade) => trade.instrument))].sort(),
    [trades],
  );
  const visible = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return trades.filter((trade) => {
      const matched = trade.buyCount > 0 && trade.sellCount > 0;
      if (instrument !== "ALL" && trade.instrument !== instrument) {
        return false;
      }
      if (mode === "matched" && !matched) return false;
      if (mode === "one-sided" && matched) return false;
      return (
        !normalized ||
        trade.instrument.toLowerCase().includes(normalized) ||
        trade.hash.toLowerCase().includes(normalized) ||
        [...trade.buyExecutions, ...trade.sellExecutions].some(
          (execution) =>
            execution.hash.toLowerCase().includes(normalized) ||
            execution.orderHashes.some((hash) =>
              hash.toLowerCase().includes(normalized),
            ),
        )
      );
    });
  }, [instrument, mode, query, trades]);
  const buyQty = visible.reduce(
    (total, trade) => total + (trade.buyQty ?? 0),
    0,
  );
  const sellQty = visible.reduce(
    (total, trade) => total + (trade.sellQty ?? 0),
    0,
  );
  const matched = visible.filter(
    (trade) => trade.buyCount > 0 && trade.sellCount > 0,
  ).length;

  return (
    <div className="workspace-page trade-page">
      <div className="workspace-header">
        <div>
          <div className="workspace-breadcrumb">
            Analytics <span>/</span> Trades
          </div>
          <h1>Transaction-time trade analysis</h1>
          <p>
            Compare BUY and SELL executions grouped at the same instrument
            Unix, with direct provenance back to Book and Order lifecycles.
          </p>
        </div>
        <div className="workspace-actions">
          <Badge variant="success">
            <span className="status-dot" />
            Flattened Trade table
          </Badge>
          <Button
            variant="outline"
            onClick={() => setRevision(Date.now())}
          >
            <RefreshCw size={15} />
            Refresh disk
          </Button>
        </div>
      </div>

      <section className="trade-kpi-grid">
        <TradeKpi label="Trade instants" value={visible.length} />
        <TradeKpi label="Two-sided exchanges" value={matched} tone="neutral" />
        <TradeKpi label="BUY quantity" value={buyQty} tone="buy" />
        <TradeKpi label="SELL quantity" value={sellQty} tone="sell" />
        <TradeKpi
          label="Net signed quantity"
          value={buyQty - sellQty}
          tone={buyQty >= sellQty ? "buy" : "sell"}
        />
      </section>

      <Card className="trade-terminal-card">
        <CardHeader>
          <div>
            <span className="section-kicker">Execution exchange tape</span>
            <CardTitle>Trades by exact event time</CardTitle>
            <CardDescription>
              One Trade row composes every execution for an instrument at one
              Unix nanosecond.
            </CardDescription>
          </div>
          <Badge variant="secondary">{formatCompact(visible.length)} rows</Badge>
        </CardHeader>
        <CardContent>
          <div className="trade-toolbar">
            <label className="trade-search">
              <Search size={14} />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Hash, lifecycle, instrument"
              />
            </label>
            <label>
              Instrument
              <select
                value={instrument}
                onChange={(event) => setInstrument(event.target.value)}
              >
                <option value="ALL">All instruments</option>
                {instruments.map((symbol) => (
                  <option key={symbol} value={symbol}>
                    {symbol}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Exchange shape
              <select
                value={mode}
                onChange={(event) =>
                  setMode(event.target.value as typeof mode)
                }
              >
                <option value="all">All</option>
                <option value="matched">BUY + SELL</option>
                <option value="one-sided">One-sided</option>
              </select>
            </label>
          </div>

          {loading || manifestLoading ? (
            <div className="trade-loading">
              {Array.from({ length: 8 }, (_, index) => (
                <Skeleton key={index} />
              ))}
            </div>
          ) : (
            <div className="trade-table">
              <div className="trade-table-head">
                <span>UTC event time</span>
                <span>Instrument</span>
                <span>VWAP / currency</span>
                <span>BUY flow</span>
                <span>SELL flow</span>
                <span>Net / unit</span>
              </div>
              {visible.slice(0, 250).map((trade) => (
                <button
                  type="button"
                  key={trade.hash}
                  onClick={() => setSelected(trade)}
                >
                  <span>
                    <strong>{formatUtcDateTime(trade.unix)}</strong>
                    <small>{trade.hash.slice(0, 14)}</small>
                  </span>
                  <span>
                    <strong>{trade.instrument}</strong>
                    <small>{trade.mic}</small>
                  </span>
                  <span>
                    <strong>{formatPrice(trade.px)}</strong>
                    <small>
                      {trade.ccy ??
                        instrumentQuoteCurrency(trade.instrument) ??
                        "—"}
                    </small>
                  </span>
                  <span className="buy">
                    <strong>{formatPrice(trade.buyQty)}</strong>
                    <small>{trade.buyCount} executions</small>
                  </span>
                  <span className="sell">
                    <strong>{formatPrice(trade.sellQty)}</strong>
                    <small>{trade.sellCount} executions</small>
                  </span>
                  <span>
                    <strong>{formatPrice(trade.netQty)}</strong>
                    <small>{trade.unit ?? "QTY"}</small>
                  </span>
                </button>
              ))}
              {!visible.length && (
                <div className="trade-empty">
                  No transaction-time groups match these filters.
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {(error || manifestError) && (
        <div className="ops-alert">{error ?? manifestError}</div>
      )}
      {selected && (
        <TradeModal trade={selected} onClose={() => setSelected(null)} />
      )}
    </div>
  );
}

function TradeKpi({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: number;
  tone?: "neutral" | "buy" | "sell";
}) {
  return (
    <div className={cn("trade-kpi", tone)}>
      <span>{label}</span>
      <strong>{formatCompact(value)}</strong>
    </div>
  );
}

function TradeModal({
  trade,
  onClose,
}: {
  trade: TradeRecord;
  onClose: () => void;
}) {
  const fallbackCcy =
    trade.ccy ??
    instrumentQuoteCurrency(trade.instrument) ??
    "—";
  useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [onClose]);
  return (
    <div
      className="trade-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section className="trade-modal" role="dialog" aria-modal="true">
        <header>
          <div>
            <span className="section-kicker">Trade provenance</span>
            <h2>{trade.instrument} execution exchange</h2>
            <p>
              {formatUtcDateTime(trade.unix)} · {formatPrice(trade.px)}{" "}
              {fallbackCcy} · {formatPrice(trade.qty)}{" "}
              {trade.unit ?? "QTY"}
            </p>
          </div>
          <Button size="icon" variant="outline" onClick={onClose}>
            <X size={16} />
          </Button>
        </header>
        <div className="trade-provenance">
          <span>Trade hash <strong>{trade.hash}</strong></span>
          <span>Book hash <strong>{trade.bookHash}</strong></span>
          <span>Net quantity <strong>{formatPrice(trade.netQty)} {trade.unit ?? "QTY"}</strong></span>
        </div>
        <div className="trade-execution-grid">
          <ExecutionExchange
            label="BUY executions"
            side="buy"
            executions={trade.buyExecutions}
            fallbackCcy={fallbackCcy}
          />
          <ExecutionExchange
            label="SELL executions"
            side="sell"
            executions={trade.sellExecutions}
            fallbackCcy={fallbackCcy}
          />
        </div>
      </section>
    </div>
  );
}

function ExecutionExchange({
  label,
  side,
  executions,
  fallbackCcy,
}: {
  label: string;
  side: "buy" | "sell";
  executions: BookExecution[];
  fallbackCcy: string;
}) {
  return (
    <section className={cn("trade-exchange", side)}>
      <header>
        {side === "buy" ? (
          <ArrowDownLeft size={16} />
        ) : (
          <ArrowUpRight size={16} />
        )}
        <strong>{label}</strong>
        <Badge variant={side === "buy" ? "bid" : "ask"}>
          {executions.length}
        </Badge>
      </header>
      <div>
        {executions.map((execution) => (
          <article key={execution.hash}>
            <span>
              <strong>
                {formatPrice(execution.px)}{" "}
                {execution.ccy ?? fallbackCcy}
              </strong>
              <small>{formatPrice(execution.qty)} {execution.unit ?? "QTY"}</small>
            </span>
            <span>
              <strong>{execution.state}</strong>
              <small>{execution.mic} · {execution.account ?? "No account"}</small>
            </span>
            <span>
              <strong>{execution.hash.slice(0, 16)}</strong>
              <small>{execution.orderHashes.length} Order links</small>
            </span>
          </article>
        ))}
        {!executions.length && (
          <div className="trade-exchange-empty">
            No {side.toUpperCase()} execution at this Unix.
          </div>
        )}
      </div>
    </section>
  );
}
