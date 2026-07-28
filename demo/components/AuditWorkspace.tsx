"use client";

import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  ClipboardCheck,
  Database,
  Filter,
  Link2,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useDiskManifest } from "@/hooks/use-disk-manifest";
import {
  fetchAuditExecutionPage,
  fetchAuditIndex,
  fetchAuditOrderPage,
} from "@/lib/disk-data";
import type {
  AuditExecution,
  AuditIndex,
  AuditIndexEntry,
  AuditKind,
  AuditOrder,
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
  formatUtcDateTime,
} from "@/lib/utils";

const DISPLAY_PAGE_SIZE = 20;
const FOCUS_CLIENT_ID = "c0114d7a";

type AuditDetail = AuditOrder | AuditExecution;

export function AuditWorkspace() {
  const [revision, setRevision] = useState(() => Date.now());
  const { manifest, loading: manifestLoading, error: manifestError } =
    useDiskManifest(revision);
  const [audit, setAudit] = useState<AuditIndex | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<AuditKind>("orders");
  const [query, setQuery] = useState("");
  const [instrument, setInstrument] = useState("ALL");
  const [state, setState] = useState("ALL");
  const [side, setSide] = useState("ALL");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<AuditIndexEntry | null>(null);
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    if (!manifest) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchAuditIndex(manifest, revision, controller.signal)
      .then(setAudit)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            reason instanceof Error
              ? reason.message
              : "Unable to read flattened audit indexes",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [manifest, revision]);

  useEffect(() => {
    setPage(0);
  }, [kind, query, instrument, state, side]);

  useEffect(() => {
    if (!manifest || !selected) {
      setDetail(null);
      return;
    }
    const controller = new AbortController();
    setDetailLoading(true);
    const request =
      selected.kind === "orders"
        ? fetchAuditOrderPage(
            manifest,
            selected.page,
            revision,
            controller.signal,
          )
        : fetchAuditExecutionPage(
            manifest,
            selected.page,
            revision,
            controller.signal,
          );
    request
      .then((result) => setDetail(result.records[selected.index] ?? null))
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            reason instanceof Error
              ? reason.message
              : "Unable to read flattened audit row",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setDetailLoading(false);
      });
    return () => controller.abort();
  }, [manifest, revision, selected]);

  const values = audit?.[kind] ?? [];
  const options = useMemo(
    () => ({
      instruments: unique(values.map((value) => value.instrument)),
      states: unique(values.map((value) => value.state)),
      sides: unique(
        values
          .map((value) => value.side)
          .filter((value): value is string => Boolean(value)),
      ),
    }),
    [values],
  );
  const normalizedQuery = query.trim().toLowerCase();
  const filtered = values.filter((value) => {
    const searchable = [
      value.hash,
      value.xhash,
      value.instrument,
      value.state,
      value.side,
      value.account,
      value.orderId,
      value.clientId,
      value.venueId,
      ...value.links,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return (
      (!normalizedQuery || searchable.includes(normalizedQuery)) &&
      (instrument === "ALL" || value.instrument === instrument) &&
      (state === "ALL" || value.state === state) &&
      (side === "ALL" || value.side === side)
    );
  });
  const pageCount = Math.max(1, Math.ceil(filtered.length / DISPLAY_PAGE_SIZE));
  const safePage = Math.min(page, pageCount - 1);
  const visible = filtered.slice(
    safePage * DISPLAY_PAGE_SIZE,
    (safePage + 1) * DISPLAY_PAGE_SIZE,
  );
  const focusOrders =
    audit?.orders
      .filter((value) => value.clientId === FOCUS_CLIENT_ID)
      .sort(compareUnix) ?? [];
  const focusXhash = focusOrders[0]?.xhash;
  const focusExecutions =
    audit?.executions
      .filter((value) => focusXhash && value.links.includes(focusXhash))
      .sort(compareUnix) ?? [];

  return (
    <div className="workspace-page audit-workspace">
      <div className="workspace-header">
        <div>
          <div className="workspace-breadcrumb">
            Operations <ChevronRight size={12} /> Audit
          </div>
          <h1>Order & execution audit</h1>
          <p>
            Inspect final flattened Parquet outputs, follow lifecycle
            transitions, and verify execution-to-order linkage.
          </p>
        </div>
        <div className="workspace-actions">
          <Badge variant="success">
            <span className="status-dot" />
            Final tables
          </Badge>
          <Button
            variant="outline"
            onClick={() => {
              setSelected(null);
              setRevision(Date.now());
            }}
          >
            <RefreshCw size={15} />
            Refresh disk
          </Button>
        </div>
      </div>

      {(error || manifestError) && (
        <div className="ops-alert">
          <ShieldCheck size={16} />
          {error ?? manifestError}
        </div>
      )}

      <section className="audit-kpi-grid">
        <AuditKpi
          label="Flattened orders"
          value={manifest?.summary.orderTableRows}
          detail="/order Parquet rows"
          loading={manifestLoading}
        />
        <AuditKpi
          label="Flattened executions"
          value={manifest?.summary.executionTableRows}
          detail="/execution Parquet rows"
          loading={manifestLoading}
        />
        <AuditKpi
          label="Priced executions"
          value={ratio(audit?.executions, (value) => value.px !== null)}
          detail="execution price completeness"
          loading={loading}
        />
        <AuditKpi
          label="Quantified executions"
          value={ratio(audit?.executions, (value) => value.qty !== null)}
          detail="fill quantity completeness"
          loading={loading}
        />
        <AuditKpi
          label="Linked executions"
          value={ratio(audit?.executions, (value) => value.linkedCount > 0)}
          detail="execution → order lifecycle"
          loading={loading}
        />
      </section>

      <LifecycleSpotlight
        orders={focusOrders}
        executions={focusExecutions}
        onSelect={setSelected}
        loading={loading}
      />

      <Card className="audit-table-card">
        <CardHeader>
          <div>
            <span className="section-kicker">Disk exploration</span>
            <CardTitle>Flattened final records</CardTitle>
            <CardDescription>
              Index-first filtering; details are fetched from bounded
              Order or Execution pages on demand.
            </CardDescription>
          </div>
          <Badge variant="secondary">{formatCompact(filtered.length)} rows</Badge>
        </CardHeader>
        <CardContent>
          <div className="audit-kind-tabs">
            <button
              className={cn(kind === "orders" && "active")}
              onClick={() => setKind("orders")}
              type="button"
            >
              Orders <span>{formatCompact(audit?.orders.length ?? 0)}</span>
            </button>
            <button
              className={cn(kind === "executions" && "active")}
              onClick={() => setKind("executions")}
              type="button"
            >
              Executions{" "}
              <span>{formatCompact(audit?.executions.length ?? 0)}</span>
            </button>
          </div>
          <div className="audit-toolbar">
            <label className="audit-search">
              <Search size={14} />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Hash, lifecycle, client, venue, account…"
              />
            </label>
            <AuditSelect
              label="Instrument"
              value={instrument}
              values={options.instruments}
              onChange={setInstrument}
            />
            <AuditSelect
              label="State"
              value={state}
              values={options.states}
              onChange={setState}
            />
            <AuditSelect
              label="Side"
              value={side}
              values={options.sides}
              onChange={setSide}
            />
          </div>

          {loading ? (
            <div className="audit-table-loading">
              {Array.from({ length: 8 }).map((_, index) => (
                <Skeleton key={index} />
              ))}
            </div>
          ) : (
            <div className="audit-table-wrap">
              <table className="audit-table">
                <thead>
                  <tr>
                    <th>Event UTC</th>
                    <th>Instrument</th>
                    <th>Lifecycle</th>
                    <th>State</th>
                    <th>Side</th>
                    <th>Price</th>
                    <th>Quantity</th>
                    <th>{kind === "orders" ? "Client / venue" : "Links"}</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((value) => (
                    <tr
                      key={`${value.kind}-${value.hash}`}
                      onClick={() => setSelected(value)}
                    >
                      <td>{formatUtcDateTime(value.unix)}</td>
                      <td><strong>{value.instrument}</strong></td>
                      <td title={value.xhash}>{value.xhash.slice(0, 14)}</td>
                      <td>
                        <Badge variant={stateVariant(value.state)}>
                          {value.state}
                        </Badge>
                      </td>
                      <td>{value.side ?? "—"}</td>
                      <td>{formatPrice(value.px)}</td>
                      <td>{formatPrice(value.qty)}</td>
                      <td>
                        {kind === "orders"
                          ? value.clientId ?? value.venueId ?? "—"
                          : `${value.linkedCount} order link`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!visible.length && (
                <div className="audit-empty">No final rows match these filters.</div>
              )}
            </div>
          )}

          <div className="audit-pagination">
            <span>
              Page {safePage + 1} / {pageCount}
            </span>
            <div>
              <Button
                size="icon"
                variant="outline"
                disabled={safePage === 0}
                onClick={() => setPage((value) => Math.max(0, value - 1))}
                aria-label="Previous audit page"
              >
                <ArrowLeft size={15} />
              </Button>
              <Button
                size="icon"
                variant="outline"
                disabled={safePage >= pageCount - 1}
                onClick={() =>
                  setPage((value) => Math.min(pageCount - 1, value + 1))
                }
                aria-label="Next audit page"
              >
                <ArrowRight size={15} />
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {selected && (
        <AuditModal
          entry={selected}
          detail={detail}
          loading={detailLoading}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}

function LifecycleSpotlight({
  orders,
  executions,
  onSelect,
  loading,
}: {
  orders: AuditIndexEntry[];
  executions: AuditIndexEntry[];
  onSelect: (entry: AuditIndexEntry) => void;
  loading: boolean;
}) {
  const events = [...orders, ...executions].sort(compareUnix);
  return (
    <Card className="lifecycle-spotlight">
      <CardHeader>
        <div>
          <span className="section-kicker">Lifecycle spotlight</span>
          <CardTitle>MSFT / {FOCUS_CLIENT_ID}</CardTitle>
          <CardDescription>
            New Order → venue acknowledgement → complete fill from the
            supplied FIX sequence.
          </CardDescription>
        </div>
        <Badge variant="success">
          <CheckCircle2 size={13} />
          {orders.length} Order · {executions.length} Execution
        </Badge>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="spotlight-skeleton" />
        ) : (
          <div className="lifecycle-flow">
            {events.map((event, index) => (
              <button
                type="button"
                key={`${event.kind}-${event.hash}`}
                onClick={() => onSelect(event)}
              >
                <span className="lifecycle-marker">
                  {index + 1}
                </span>
                <small>{event.kind === "orders" ? "ORDER" : "EXECUTION"}</small>
                <strong>{event.state}</strong>
                <span>{formatUtcDateTime(event.unix)}</span>
                <span>
                  {formatPrice(event.px)} × {formatPrice(event.qty)}
                </span>
              </button>
            ))}
            {!events.length && (
              <div className="audit-empty">
                Lifecycle not present in the current flattened dataset.
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function AuditKpi({
  label,
  value,
  detail,
  loading,
}: {
  label: string;
  value: string | number | undefined;
  detail: string;
  loading: boolean;
}) {
  return (
    <Card className="audit-kpi">
      <CardContent>
        <span>{label}</span>
        {loading ? <Skeleton /> : <strong>{value ?? "—"}</strong>}
        <small>{detail}</small>
      </CardContent>
    </Card>
  );
}

function AuditSelect({
  label,
  value,
  values,
  onChange,
}: {
  label: string;
  value: string;
  values: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="audit-select">
      <Filter size={13} />
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="ALL">All</option>
        {values.map((option) => (
          <option value={option} key={option}>{option}</option>
        ))}
      </select>
    </label>
  );
}

function AuditModal({
  entry,
  detail,
  loading,
  onClose,
}: {
  entry: AuditIndexEntry;
  detail: AuditDetail | null;
  loading: boolean;
  onClose: () => void;
}) {
  useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [onClose]);
  const isOrder = entry.kind === "orders";
  const order = isOrder ? (detail as AuditOrder | null) : null;
  const execution = !isOrder ? (detail as AuditExecution | null) : null;
  const specificFields: [string, string][] = order
    ? [
        ["Order ID", order.orderId ?? "—"],
        ["Client ID", order.clientId ?? "—"],
        ["Venue ID", order.venueId ?? "—"],
        ["Version", String(order.version)],
        ["Time in force", order.tif ?? "—"],
        ["Reject reason", order.rejectReason ?? "—"],
        ["Indicative", order.indicative ? "Yes" : "No"],
        [
          "Linked executions",
          order.linkedExecutions.join(", ") || "—",
        ],
      ]
    : [
        [
          "Linked order lifecycles",
          execution?.orderHashes.join(", ") || "—",
        ],
      ];
  const fields: [string, string][] = detail
    ? [
        ["Observation hash", detail.hash],
        ["Lifecycle hash", detail.xhash],
        ["Book hash", detail.bookHash],
        ["Book lifecycle", detail.bookXhash],
        ["Event UTC", formatUtcDateTime(detail.unix)],
        ["Book UTC", formatUtcDateTime(detail.bookUnix)],
        ["Instrument", detail.bookInstrument],
        ["Book side", detail.bookSide],
        ["State", detail.state],
        ["Side", detail.side ?? "—"],
        ["Price", formatPrice(detail.px)],
        ["Quantity", formatPrice(detail.qty)],
        ["MIC", detail.mic],
        ["Currency", detail.ccy ?? "—"],
        ["Account", detail.account ?? "—"],
        ["Sender", detail.senderSession ?? "—"],
        ["Target", detail.targetSession ?? "—"],
        ...specificFields,
      ]
    : [];
  return (
    <div
      className="audit-modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section className="audit-modal" role="dialog" aria-modal="true">
        <header>
          <div>
            <span className="section-kicker">Flattened row evidence</span>
            <h2>{isOrder ? "Order" : "Execution"} detail</h2>
            <p>{formatUtcDateTime(entry.unix)}</p>
          </div>
          <Button size="icon" variant="outline" onClick={onClose}>
            <X size={17} />
          </Button>
        </header>
        <div className="audit-modal-source">
          <Database size={14} />
          <span>
            {isOrder ? "/order" : "/execution"} / instrument=
            {entry.instrument} / UTC date partition
          </span>
          <Badge variant="success">Parquet read-back</Badge>
        </div>
        {loading ? (
          <div className="audit-modal-loading">
            {Array.from({ length: 12 }).map((_, index) => (
              <Skeleton key={index} />
            ))}
          </div>
        ) : (
          <div className="audit-detail-grid">
            {fields.map(([label, value]) => (
              <div key={label}>
                <span>{label}</span>
                <strong title={value}>{value}</strong>
              </div>
            ))}
          </div>
        )}
        <footer>
          <Link2 size={14} />
          Stable lifecycle linkage is based on `xhash`; observation identity
          remains `hash`.
        </footer>
      </section>
    </div>
  );
}

function ratio(
  values: AuditIndexEntry[] | undefined,
  predicate: (value: AuditIndexEntry) => boolean,
) {
  if (!values?.length) return "—";
  return `${(
    (values.filter(predicate).length / values.length) *
    100
  ).toFixed(1)}%`;
}

function unique(values: string[]) {
  return [...new Set(values)].sort();
}

function compareUnix(left: AuditIndexEntry, right: AuditIndexEntry) {
  return Number(BigInt(left.unix) - BigInt(right.unix));
}

function stateVariant(state: string) {
  if (state === "FILLED" || state === "ACTIVE") return "success" as const;
  if (state === "REJECTED" || state === "CANCELLED") return "danger" as const;
  return "secondary" as const;
}
