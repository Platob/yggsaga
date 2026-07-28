"use client";

import Link from "next/link";
import {
  Activity,
  ArrowRight,
  DatabaseZap,
  Gauge,
  Layers3,
  Radio,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";
import { useDiskManifest } from "@/hooks/use-disk-manifest";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn, formatBytes, formatCompact } from "@/lib/utils";

export function HomeDashboard() {
  const [revision, setRevision] = useState(() => Date.now());
  const { manifest, loading } = useDiskManifest(revision);
  const summary = manifest?.summary;

  return (
    <div className="home-page">
      <section className="hero-section">
        <div className="hero-glow hero-glow-one" />
        <div className="hero-glow hero-glow-two" />
        <div className="hero-copy-block">
          <Badge variant="secondary">
            <Radio size={12} />
            Event-time market intelligence
          </Badge>
          <h1>
            Trading data,
            <span> reconstructed with evidence.</span>
          </h1>
          <p>
            Saga turns raw FIX captures into auditable records, replayable
            order books, and production-grade market quality signals.
          </p>
          <div className="hero-actions">
            <Link
              href="/ingestion"
              className={cn(buttonVariants({ size: "lg" }))}
            >
              Open ingestion
              <ArrowRight size={16} />
            </Link>
            <Link
              href="/trading"
              className={cn(
                buttonVariants({ variant: "outline", size: "lg" }),
              )}
            >
              Explore trading
              <Activity size={16} />
            </Link>
          </div>
          <div className="hero-trust">
            <span>
              <ShieldCheck size={15} />
              Lossless FIX evidence
            </span>
            <span>
              <DatabaseZap size={15} />
              Refreshable disk datasets
            </span>
            <span>
              <Layers3 size={15} />
              Event-local books
            </span>
          </div>
        </div>
        <MarketAnimation />
      </section>

      <section className="home-metrics">
        <div className="section-heading compact">
          <div>
            <span className="section-kicker">Validated dataset</span>
            <h2>Operational pulse</h2>
          </div>
          <button
            className="icon-text-button"
            type="button"
            onClick={() => setRevision(Date.now())}
          >
            <RefreshCw size={14} />
            Refresh from disk
          </button>
        </div>
        <div className="metric-card-grid">
          <HomeMetric
            icon={<DatabaseZap size={17} />}
            label="Messages"
            value={
              summary ? formatCompact(summary.messageCount) : undefined
            }
            detail="unique normalized observations"
            loading={loading}
          />
          <HomeMetric
            icon={<Activity size={17} />}
            label="Book states"
            value={
              summary ? formatCompact(summary.bookSnapshots) : undefined
            }
            detail="event and scheduled snapshots"
            loading={loading}
          />
          <HomeMetric
            icon={<Gauge size={17} />}
            label="Parse success"
            value={
              summary
                ? `${((1 - summary.parseErrorRate) * 100).toFixed(2)}%`
                : undefined
            }
            detail="raw tags retained on every error"
            loading={loading}
          />
          <HomeMetric
            icon={<Layers3 size={17} />}
            label="Source volume"
            value={
              summary ? formatBytes(summary.sourceBytes) : undefined
            }
            detail={`${summary?.instrumentCount ?? "—"} instruments`}
            loading={loading}
          />
        </div>
      </section>

      <section className="capability-section">
        <div className="section-heading">
          <div>
            <span className="section-kicker">One coherent workflow</span>
            <h2>From archive to market state</h2>
          </div>
          <p>
            Every layer stays independently inspectable, refreshable, and
            traceable to the source observation.
          </p>
        </div>
        <div className="capability-grid">
          <Capability
            step="01"
            title="Business understanding"
            text="Reconstruct auditable instrument state, preserve lifecycle evidence, and expose queryable trading events."
            icon={<ShieldCheck />}
          />
          <Capability
            step="02"
            title="Data acquisition"
            text="Stream FIX ZIP sources through independent instrument workers into Arrow and Hive-partitioned Parquet."
            icon={<DatabaseZap />}
          />
          <Capability
            step="03"
            title="Data modelization"
            text="Separate Message, Book, Order, and Execution grains while retaining hashes, UTC nanos, and raw tags."
            icon={<Layers3 />}
          />
          <Capability
            step="04"
            title="Process KPIs"
            text="Measure completeness, parse quality, record-key uniqueness, partition coverage, and event parity."
            icon={<Gauge />}
          />
        </div>
      </section>
    </div>
  );
}

function MarketAnimation() {
  const bars = [28, 46, 35, 61, 52, 73, 58, 81, 68, 90, 77, 96];
  return (
    <div className="market-animation" aria-label="Animated market preview">
      <div className="market-window-head">
        <div>
          <span className="live-signal" />
          <strong>BTCUSD</strong>
          <small>replay stream</small>
        </div>
        <Badge variant="success">LIVE</Badge>
      </div>
      <div className="market-price-row">
        <div>
          <span>Mid price</span>
          <strong>68,442.18</strong>
        </div>
        <span className="positive-change">+1.82%</span>
      </div>
      <div className="animated-chart">
        <svg viewBox="0 0 560 210" preserveAspectRatio="none">
          <defs>
            <linearGradient id="heroArea" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#31e981" stopOpacity=".34" />
              <stop offset="100%" stopColor="#31e981" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path
            className="hero-area"
            d="M0 174 C35 165 48 130 82 139 S132 111 165 124 S214 83 250 101 S303 70 336 77 S385 37 421 59 S474 22 512 35 S545 17 560 10 L560 210 L0 210 Z"
          />
          <path
            className="hero-line"
            d="M0 174 C35 165 48 130 82 139 S132 111 165 124 S214 83 250 101 S303 70 336 77 S385 37 421 59 S474 22 512 35 S545 17 560 10"
          />
        </svg>
        <div className="chart-bars">
          {bars.map((height, index) => (
            <i
              key={index}
              style={{
                height: `${height}%`,
                animationDelay: `${index * 90}ms`,
              }}
            />
          ))}
        </div>
      </div>
      <div className="market-mini-grid">
        <div>
          <span>Best bid</span>
          <strong className="bid-text">68,439.20</strong>
        </div>
        <div>
          <span>Spread</span>
          <strong>2.98</strong>
        </div>
        <div>
          <span>Best ask</span>
          <strong className="ask-text">68,442.18</strong>
        </div>
      </div>
    </div>
  );
}

function HomeMetric({
  icon,
  label,
  value,
  detail,
  loading,
}: {
  icon: React.ReactNode;
  label: string;
  value?: string;
  detail: string;
  loading: boolean;
}) {
  return (
    <Card className="home-metric-card">
      <CardContent>
        <span className="metric-icon">{icon}</span>
        <span>{label}</span>
        {loading ? <Skeleton className="metric-skeleton" /> : <strong>{value}</strong>}
        <small>{detail}</small>
      </CardContent>
    </Card>
  );
}

function Capability({
  step,
  title,
  text,
  icon,
}: {
  step: string;
  title: string;
  text: string;
  icon: React.ReactNode;
}) {
  return (
    <Card className="capability-card">
      <CardHeader>
        <span className="capability-icon">{icon}</span>
        <span className="capability-step">{step}</span>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{text}</CardDescription>
      </CardHeader>
    </Card>
  );
}
