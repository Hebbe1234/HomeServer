import { useState } from "react";

import {
  GRANULARITIES,
  useClaudeUsage,
  type ClaudeUsage,
  type Granularity,
  type UsageBucket,
  type UsageHeadline,
} from "../api/claudeUsage";

type Tab = "model" | "project" | "kind";
const TABS: { id: Tab; label: string }[] = [
  { id: "model", label: "Model" },
  { id: "project", label: "Project" },
  { id: "kind", label: "Token kind" },
];

export function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}

const formatCost = (usd: number) => `$${usd.toFixed(2)}`;

function formatChange(pct: number | null): string {
  if (pct === null) return "no previous";
  const arrow = pct > 0 ? "▲" : pct < 0 ? "▼" : "=";
  return `${arrow} ${Math.abs(Math.round(pct))}%`;
}

function bucketLabel(b: UsageBucket, granularity: string): string {
  const d = new Date(b.start);
  if (granularity === "hour") return `${String(d.getHours()).padStart(2, "0")}:00`;
  if (granularity === "month") return d.toLocaleDateString("en-GB", { month: "short", year: "numeric" });
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function Headline({ label, h }: { label: string; h: UsageHeadline }) {
  return (
    <div className="cu-head" data-testid={`cu-head-${label}`}>
      <div className="dev-label">{label}</div>
      <div className="cu-head-value">{formatTokens(h.tokens)}</div>
      <div className="cu-head-sub">
        ≈ {formatCost(h.estimated_cost_usd)} <span className="cu-est">estimate</span>
      </div>
      <div className="cu-head-sub">
        {formatChange(h.change_tokens_pct)} tokens · {formatChange(h.change_cost_pct)} cost vs previous
      </div>
    </div>
  );
}

function Bars({
  buckets,
  granularity,
  selected,
  onSelect,
}: {
  buckets: UsageBucket[];
  granularity: string;
  selected: string | null;
  onSelect: (start: string | null) => void;
}) {
  const max = Math.max(1, ...buckets.map((b) => b.total_tokens));
  return (
    <div className="cu-bars" role="group" aria-label="Tokens per period">
      {buckets.map((b) => {
        const label = bucketLabel(b, granularity);
        const on = selected === b.start;
        return (
          <button
            key={b.start}
            type="button"
            className={`cu-bar${on ? " cu-bar-on" : ""}`}
            aria-pressed={on}
            aria-label={`${label}: ${formatTokens(b.total_tokens)} tokens, about ${formatCost(b.estimated_cost_usd)}`}
            title={`${label} · ${formatTokens(b.total_tokens)} tokens`}
            onClick={() => onSelect(on ? null : b.start)}
          >
            <span className="cu-fill" style={{ height: `${(b.total_tokens / max) * 100}%` }} />
          </button>
        );
      })}
    </div>
  );
}

function Breakdown({ data }: { data: ClaudeUsage }) {
  const [tab, setTab] = useState<Tab>("model");
  const rows =
    tab === "model"
      ? data.by_model.map((r) => ({ key: r.key, tokens: r.total_tokens, cost: r.estimated_cost_usd }))
      : tab === "project"
        ? data.by_project.map((r) => ({ key: r.key, tokens: r.total_tokens, cost: r.estimated_cost_usd }))
        : data.by_token_kind.map((r) => ({ key: r.kind, tokens: r.tokens, cost: r.estimated_cost_usd }));
  return (
    <div className="cu-breakdown">
      <div className="cu-tabs" role="tablist" aria-label="Breakdown by">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={`cu-tab${tab === t.id ? " cu-tab-on" : ""}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <ul className="cu-rows" aria-label="Breakdown">
        {rows.length === 0 && <li className="empty">Nothing in this period</li>}
        {rows.map((r) => (
          <li key={r.key} className="cu-row">
            <span className="cu-key">{r.key}</span>
            <span className="cu-num">{formatTokens(r.tokens)}</span>
            <span className="cu-num">≈ {formatCost(r.cost)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Breakdown of one tapped bar: refetches the window of that bucket. */
function SelectedBreakdown({ bucket, granularity }: { bucket: UsageBucket; granularity: Granularity }) {
  const { data } = useClaudeUsage({ granularity, from: bucket.start, to: bucket.end });
  return data ? <Breakdown data={data} /> : <div className="cu-breakdown cu-pending" />;
}

/** Claude token usage: headline numbers, one bar chart with a granularity switch and a breakdown. */
export function ClaudeUsageSection({ preloaded }: { preloaded?: ClaudeUsage | null } = {}) {
  const [granularity, setGranularity] = useState<Granularity>("auto");
  const [selected, setSelected] = useState<string | null>(null);
  const { data, loading, failed, notEnabled } = useClaudeUsage({ granularity }, preloaded);

  if (notEnabled) return <p className="empty">Claude usage is not enabled</p>;
  const bucket = data?.buckets.find((b) => b.start === selected) ?? null;
  return (
    <section className="cu" aria-label="Claude usage" aria-busy={loading}>
      <h2 className="cu-title">Claude usage</h2>
      {failed && !data && <p className="empty">Claude usage could not be loaded</p>}
      <div className="cu-heads">
        {data ? (
          <>
            <Headline label="This hour" h={data.headlines.this_hour} />
            <Headline label="This week" h={data.headlines.this_week} />
            <Headline label="This month" h={data.headlines.this_month} />
          </>
        ) : (
          <div className="cu-head cu-pending" />
        )}
      </div>
      <div className="cu-switch" role="group" aria-label="Granularity">
        {GRANULARITIES.map((g) => (
          <button
            key={g}
            type="button"
            className={`cu-tab${granularity === g ? " cu-tab-on" : ""}`}
            aria-pressed={granularity === g}
            onClick={() => {
              setGranularity(g);
              setSelected(null);
            }}
          >
            {g[0]?.toUpperCase()}
            {g.slice(1)}
          </button>
        ))}
      </div>
      {data && (
        <Bars
          buckets={data.buckets}
          granularity={data.granularity}
          selected={selected}
          onSelect={setSelected}
        />
      )}
      {!data && <div className="cu-bars cu-pending" />}
      <p className="cu-scope">
        {bucket ? (
          <>
            {bucketLabel(bucket, data?.granularity ?? "day")} ·{" "}
            <button type="button" className="cu-link" onClick={() => setSelected(null)}>
              Total
            </button>
          </>
        ) : (
          "Total, whole period"
        )}
      </p>
      {data && bucket && <SelectedBreakdown bucket={bucket} granularity={data.granularity as Granularity} />}
      {data && !bucket && <Breakdown data={data} />}
    </section>
  );
}
