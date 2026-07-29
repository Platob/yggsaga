"use client";

import {
  Archive,
  ArrowRight,
  BookOpen,
  Boxes,
  CheckCircle2,
  Database,
  FileText,
  Gauge,
  GitBranch,
  Layers3,
  RefreshCw,
  ShieldCheck,
  Shuffle,
  Sparkles,
  TableProperties,
  Timer,
} from "lucide-react";
import { useState } from "react";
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
import {
  formatCompact,
  formatUtcDateTime,
} from "@/lib/utils";
import {
  DATASET_SCHEMAS,
  type DatasetSchema,
} from "@/lib/schema-reference";

export function PresentationWorkspace() {
  const [revision, setRevision] = useState(() => Date.now());
  const [activeSchemaName, setActiveSchemaName] =
    useState<DatasetSchema["name"]>("Message");
  const { manifest, loading, error } = useDiskManifest(revision);
  const summary = manifest?.summary;
  const activeSchema =
    DATASET_SCHEMAS.find(({ name }) => name === activeSchemaName) ??
    DATASET_SCHEMAS[0];
  const parseSuccess = summary
    ? (1 - summary.parseErrorRate) * 100
    : 0;

  return (
    <div className="workspace-page presentation-page">
      <section className="presentation-hero">
        <div>
          <Badge variant="success">60-minute walkthrough</Badge>
          <span className="section-kicker">Saga market data platform</span>
          <h1>From heterogeneous FIX evidence to queryable market truth</h1>
          <p>
            A defensible architecture for ingestion, normalization,
            instrument-parallel replay, market enrichment, quality controls,
            and final analytical tables.
          </p>
          <div className="presentation-actions">
            <Button
              variant="outline"
              onClick={() => setRevision(Date.now())}
            >
              <RefreshCw size={15} />
              Refresh evidence
            </Button>
            <span>
              Last materialization {formatUtcDateTime(manifest?.generatedAt)}
            </span>
          </div>
        </div>
        <div className="presentation-scorecard">
          <PresentationMetric
            label="Source rows"
            value={summary?.inputRows}
          />
          <PresentationMetric
            label="Normalized messages"
            value={summary?.messageCount}
          />
          <PresentationMetric
            label="Parse success"
            value={summary ? `${parseSuccess.toFixed(2)}%` : undefined}
          />
          <PresentationMetric
            label="Book states"
            value={summary?.bookSnapshots}
          />
          <PresentationMetric
            label="Final records"
            value={
              summary
                ? summary.orderTableRows +
                  summary.executionTableRows +
                  summary.tradeTableRows
                : undefined
            }
          />
          <PresentationMetric
            label="Instruments"
            value={summary?.instrumentCount}
          />
        </div>
      </section>

      <section className="presentation-section">
        <SectionHeading
          icon={<Timer size={18} />}
          kicker="Presentation plan"
          title="A 60-minute evidence-led session"
          copy="Each section connects a business requirement to an implemented control and visible result."
        />
        <div className="presentation-agenda">
          {[
            ["00–08", "Business understanding", "FIX evidence, lifecycle identity, event time, and market state."],
            ["08–20", "Data acquisition", "ZIP, text, custom Message lists, batching, and Parquet partitions."],
            ["20–35", "Modelization", "Message → Order/Execution → Book → Trade and final discovery tables."],
            ["35–47", "Replay & scalability", "Sorted instrument workers, live-order indexes, snapshots, and parallel sinks."],
            ["47–56", "Quality assurance", "Deduplication, rejection, autofill, lifecycle, parity, and integration tests."],
            ["56–60", "Trade-offs & questions", "Evidence preservation, inferred fields, local demo limits, and scale-out path."],
          ].map(([time, title, copy]) => (
            <article key={time}>
              <span>{time} min</span>
              <strong>{title}</strong>
              <p>{copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="presentation-section">
        <SectionHeading
          icon={<GitBranch size={18} />}
          kicker="Data acquisition & pipeline"
          title="Parse once, isolate by instrument, enrich in event order"
          copy="Transport detection is separated from message semantics, so every source reaches one normalization contract."
        />
        <div className="presentation-pipeline">
          <PipelineNode
            icon={<Archive size={18} />}
            label="Inputs"
            detail="ZIP · TXT/LOG · bytes · Message list · randomizer"
          />
          <ArrowRight />
          <PipelineNode
            icon={<FileText size={18} />}
            label="Message"
            detail="Repeated FIX tags · errors · hash/rtype dedupe"
          />
          <ArrowRight />
          <PipelineNode
            icon={<GitBranch size={18} />}
            label="Instrument fan-out"
            detail="Sorted event-time workers and date partitions"
          />
          <ArrowRight />
          <PipelineNode
            icon={<BookOpen size={18} />}
            label="Book replay"
            detail="Live Orders · local events · BBO · VWAP · snapshots"
          />
          <ArrowRight />
          <div className="presentation-parallel">
            <PipelineNode
              icon={<TableProperties size={17} />}
              label="Order"
              detail="Lifecycle event table"
            />
            <PipelineNode
              icon={<Database size={17} />}
              label="Execution"
              detail="Timestamp-local fills"
            />
            <PipelineNode
              icon={<Shuffle size={17} />}
              label="Trade"
              detail="Same-Unix execution exchange"
            />
          </div>
        </div>
        <div className="presentation-decisions">
          <Decision
            title="Why instrument workers?"
            text="A Book is instrument-local state. Partitioning by instrument removes shared mutable depth, preserves deterministic ordering, and creates a natural Spark/Arrow unit of parallelism."
          />
          <Decision
            title="Why Parquet after each layer?"
            text="Column pruning, predicate pushdown, Spark compatibility, replacement-safe partitions, and a durable boundary between replay and analytics."
          />
          <Decision
            title="Why preserve raw FIX tags?"
            text="Normalized fields may be inferred. Repeated tags and parse errors remain available as immutable evidence for audit and rule changes."
          />
        </div>
      </section>

      <section className="presentation-section model-section">
        <SectionHeading
          icon={<Boxes size={18} />}
          kicker="Data modelization"
          title="Tables are optimized for their consumer"
          copy="The raw layer is complete; stateful layers are enriched; discovery layers are flat and easy to query."
        />
        <div className="presentation-table-grid">
          <ModelTable
            name="message/"
            grain="One normalized protocol role"
            keys="rtype + hash"
            fields="FIX tags, errors, Unix fields, instrument, side, px/ccy, qty/unit"
            use="Audit, reprocessing, replay input"
          />
          <ModelTable
            name="book/"
            grain="One instrument + event/snapshot Unix"
            keys="instrument + unix"
            fields="BBO, last side bests, spread, reference price, imbalance, VWAP, live Orders, local events"
            use="Trading replay and market enrichment"
          />
          <ModelTable
            name="order/"
            grain="One Book-local Order event"
            keys="instrument + book_unix + side + hash"
            fields="Lifecycle, state, IDs, price/ccy, quantity/unit, rejection"
            use="Order audit and lifecycle analytics"
          />
          <ModelTable
            name="execution/"
            grain="One Book-local Execution"
            keys="instrument + book_unix + side + hash"
            fields="Fill price/ccy, quantity/unit, linked Order lifecycle hashes"
            use="Fill quality and execution audit"
          />
          <ModelTable
            name="trade/"
            grain="One instrument + transaction Unix"
            keys="instrument + unix + hash"
            fields="BUY/SELL executions, VWAP, gross and signed quantities"
            use="Trade flow and same-time exchange analysis"
          />
        </div>
      </section>

      <section className="presentation-section">
        <SectionHeading
          icon={<Layers3 size={18} />}
          kicker="Lineage, schemas & filesystem"
          title="Every analytical row has a visible source and storage boundary"
          copy="Logical lineage, physical columns, and demo paths use the same layer names so the walkthrough can move directly from architecture to files."
        />
        <div className="presentation-lineage-layout">
          <div className="presentation-lineage">
            <LineageRow
              from="ZIP · TXT · custom"
              to="Message"
              rule="Parse repeated tags, retain errors, split normalized roles"
              keyCode="rtype + hash"
            />
            <LineageRow
              from="Message"
              to="Book"
              rule="Route by instrument, sort Unix, replay lifecycle state"
              keyCode="instrument + unix"
            />
            <LineageRow
              from="Book"
              to="Order / Execution"
              rule="Explode only timestamp-local event collections"
              keyCode="book_unix + side + hash"
            />
            <LineageRow
              from="Book Executions"
              to="Trade"
              rule="Compose exact instrument/Unix BUY and SELL flows"
              keyCode="instrument + unix + hash"
            />
            <LineageRow
              from="Parquet"
              to="Browser resources"
              rule="Polars validation, bounded pages, instrument files"
              keyCode="manifest revision"
            />
          </div>
          <div className="presentation-filesystem">
            <header>
              <Database size={15} />
              <strong>Demo filesystem</strong>
            </header>
            <pre>{`demo/
├─ public/fix_logs.txt.zip
├─ data/
│  ├─ message/cat=.../instrument=.../unix_date=.../
│  ├─ book/instrument=.../unix_date=.../
│  ├─ order/instrument=.../unix_date=.../
│  ├─ execution/instrument=.../unix_date=.../
│  └─ trade/instrument=.../unix_date=.../
├─ public/data/
│  ├─ manifest.json
│  ├─ records/page-*.json
│  ├─ books/{instrument}.json
│  ├─ audit/{orders,executions}/page-*.json
│  └─ trades/index.json
├─ app/{ingestion,trading,trades,audit,presentation}/
└─ scripts/{run_pipeline,build_demo_data}.py`}</pre>
          </div>
        </div>
        <div className="presentation-schema-dictionary">
          <div
            aria-label="Persisted data schemas"
            className="schema-dataset-tabs"
            role="tablist"
          >
            {DATASET_SCHEMAS.map((schema) => (
              <button
                aria-selected={schema.name === activeSchema.name}
                className={schema.name === activeSchema.name ? "active" : ""}
                key={schema.name}
                onClick={() => setActiveSchemaName(schema.name)}
                role="tab"
                type="button"
              >
                <strong>{schema.name}</strong>
                <span>{schema.fields.length} fields</span>
              </button>
            ))}
          </div>
          <div className="schema-contract">
            <div>
              <span>Physical path</span>
              <code>{activeSchema.path}</code>
            </div>
            <div>
              <span>Row grain</span>
              <strong>{activeSchema.grain}</strong>
            </div>
            <div>
              <span>Unique key</span>
              <code>{activeSchema.key}</code>
            </div>
            <div>
              <span>Hive partitions</span>
              <code>{activeSchema.partitions}</code>
            </div>
          </div>
          <div className="schema-field-table-wrap" role="tabpanel">
            <table className="schema-field-table">
              <thead>
                <tr>
                  <th>Field name</th>
                  <th>Physical type</th>
                  <th>Nullable</th>
                  <th>Business description</th>
                </tr>
              </thead>
              <tbody>
                {activeSchema.fields.map((schemaField) => (
                  <tr key={schemaField.name}>
                    <td><code>{schemaField.name}</code></td>
                    <td><code>{schemaField.type}</code></td>
                    <td>
                      <Badge
                        variant={schemaField.nullable ? "secondary" : "success"}
                      >
                        {schemaField.nullable ? "Yes" : "No"}
                      </Badge>
                    </td>
                    <td>{schemaField.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="presentation-section assurance-section">
        <SectionHeading
          icon={<ShieldCheck size={18} />}
          kicker="Quality assurance"
          title="Controls are explicit, measurable, and replayable"
          copy="Rules are applied in layers so raw evidence is never confused with reconstructed market state."
        />
        <div className="assurance-grid">
          <Assurance
            title="Ingestion controls"
            values={[
              "ZIP structure or plain text auto-detection",
              "Row and byte bounded Arrow batches",
              "Deterministic (rtype, hash) deduplication",
              "Half-open event-time filtering",
            ]}
          />
          <Assurance
            title="Normalization controls"
            values={[
              "Tag 60 event Unix; tag 52 creation Unix",
              "Separate Order and Execution roles from reports",
              "Two-sided source events split with stable hashes",
              "Tag-specific errors preserve unsupported evidence",
            ]}
          />
          <Assurance
            title="Book controls"
            values={[
              "One live Order per lifecycle xhash",
              "Terminal and zero-quantity Orders leave depth",
              "Execution events never carry to the next Book",
              "Scheduled snapshots contain live state but no local events",
            ]}
          />
          <Assurance
            title="Autofill & rejection"
            values={[
              "Inherit sparse Order fields from its previous version",
              "Use side last-traded price for quantified unpriced Orders",
              "Terminal missing Order quantity becomes zero",
              "Unresolved price + qty + state becomes REJECTED",
            ]}
          />
        </div>
      </section>

      <section className="presentation-section">
        <SectionHeading
          icon={<Gauge size={18} />}
          kicker="KPIs and final results"
          title="Measure both process quality and market usefulness"
          copy="The dashboard reads regenerated disk resources rather than holding the complete dataset in application memory."
        />
        <div className="presentation-result-grid">
          <Result
            label="Hash uniqueness"
            value={
              summary
                ? `${(
                    (summary.uniqueMessages / summary.messageCount) *
                    100
                  ).toFixed(2)}%`
                : "—"
            }
            detail={`${summary?.duplicateMessages ?? 0} duplicate source rows`}
          />
          <Result
            label="Parse quality"
            value={summary ? `${parseSuccess.toFixed(2)}%` : "—"}
            detail={`${summary?.parseErrors ?? 0} records routed for review`}
          />
          <Result
            label="Lifecycle output"
            value={formatCompact(summary?.orderTableRows ?? 0)}
            detail="flat Order events"
          />
          <Result
            label="Execution output"
            value={formatCompact(summary?.executionTableRows ?? 0)}
            detail="linked Execution rows"
          />
          <Result
            label="Trade output"
            value={formatCompact(summary?.tradeTableRows ?? 0)}
            detail={`${summary?.matchedTradeRows ?? 0} two-sided instants`}
          />
          <Result
            label="Replay output"
            value={formatCompact(summary?.bookSnapshots ?? 0)}
            detail={`${summary?.scheduledSnapshots ?? 0} scheduled snapshots`}
          />
        </div>
      </section>

      <section className="presentation-section tradeoff-section">
        <SectionHeading
          icon={<Sparkles size={18} />}
          kicker="Assumptions and trade-offs"
          title="What is inferred, and what remains source truth"
          copy="The design favors explainability and repeatability over hiding sparse or imperfect source data."
        />
        <div className="tradeoff-grid">
          <Decision
            title="Inference is isolated"
            text="Raw Message price and quantity stay sparse. Previous-state completion and fill defaults exist only in typed Orders, Executions, Books, and Trades."
          />
          <Decision
            title="Event time wins"
            text="Tag 60 drives market order; capture and creation times remain separate. This supports late-arrival analysis without corrupting replay order."
          />
          <Decision
            title="Exact Unix Trade grouping"
            text="Trade rows group executions only when instrument and nanosecond Unix match. It is deterministic, but does not claim economic matching without a source trade identifier."
          />
          <Decision
            title="Local demo, distributed shape"
            text="Polars proves the pipeline locally. Arrow schemas, Parquet partitions, and instrument isolation retain a direct path to Spark mapInArrow execution."
          />
        </div>
      </section>

      {error && <div className="ops-alert">{error}</div>}
      {loading && (
        <div className="presentation-loading">
          <Layers3 size={16} /> Refreshing persisted evidence…
        </div>
      )}
    </div>
  );
}

function SectionHeading({
  icon,
  kicker,
  title,
  copy,
}: {
  icon: React.ReactNode;
  kicker: string;
  title: string;
  copy: string;
}) {
  return (
    <div className="presentation-heading">
      <span>{icon}</span>
      <div>
        <small>{kicker}</small>
        <h2>{title}</h2>
        <p>{copy}</p>
      </div>
    </div>
  );
}

function PresentationMetric({
  label,
  value,
}: {
  label: string;
  value: number | string | undefined;
}) {
  return (
    <div>
      <span>{label}</span>
      <strong>
        {typeof value === "number" ? formatCompact(value) : (value ?? "—")}
      </strong>
    </div>
  );
}

function PipelineNode({
  icon,
  label,
  detail,
}: {
  icon: React.ReactNode;
  label: string;
  detail: string;
}) {
  return (
    <div className="presentation-pipeline-node">
      <span>{icon}</span>
      <strong>{label}</strong>
      <small>{detail}</small>
    </div>
  );
}

function Decision({ title, text }: { title: string; text: string }) {
  return (
    <article>
      <CheckCircle2 size={16} />
      <div>
        <strong>{title}</strong>
        <p>{text}</p>
      </div>
    </article>
  );
}

function LineageRow({
  from,
  to,
  rule,
  keyCode,
}: {
  from: string;
  to: string;
  rule: string;
  keyCode: string;
}) {
  return (
    <article>
      <strong>{from}</strong>
      <ArrowRight size={15} />
      <strong>{to}</strong>
      <p>{rule}</p>
      <code>{keyCode}</code>
    </article>
  );
}

function ModelTable({
  name,
  grain,
  keys,
  fields,
  use,
}: {
  name: string;
  grain: string;
  keys: string;
  fields: string;
  use: string;
}) {
  return (
    <article>
      <header>
        <Database size={16} />
        <strong>{name}</strong>
      </header>
      <dl>
        <div><dt>Grain</dt><dd>{grain}</dd></div>
        <div><dt>Key</dt><dd>{keys}</dd></div>
        <div><dt>Content</dt><dd>{fields}</dd></div>
        <div><dt>Consumer</dt><dd>{use}</dd></div>
      </dl>
    </article>
  );
}

function Assurance({
  title,
  values,
}: {
  title: string;
  values: string[];
}) {
  return (
    <article>
      <strong>{title}</strong>
      <ul>
        {values.map((value) => (
          <li key={value}><CheckCircle2 size={13} /> {value}</li>
        ))}
      </ul>
    </article>
  );
}

function Result({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </div>
  );
}
