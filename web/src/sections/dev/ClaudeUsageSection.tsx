import { fetchClaudeUsage, UsageNotEnabled, type ClaudeUsage, type UsageHeadline } from "../../api/claudeUsage";
import { ClaudeUsageSection as ClaudeUsageCard, formatTokens } from "../../components/ClaudeUsageSection";
import { Fold } from "../../components/Fold";
import { usePolled } from "../../hooks/usePolled";
import { sectionHref } from "../../route";
import { defineSection, type ViewProps } from "../types";
import { DEV_POLL_MS } from "./useDevActivity";

/** "off" when the hub has no Claude usage source switched on. */
type Usage = ClaudeUsage | "off";
type Answer = { usage: ClaudeUsage } | "off";

const money = (usd: number) => `$${usd.toFixed(2)}`;

function versus(pct: number | null, earlier: string): string {
  if (pct === null) return "no previous period";
  const arrow = pct > 0 ? "▲" : pct < 0 ? "▼" : "=";
  return `${arrow} ${Math.abs(Math.round(pct))}% vs ${earlier}`;
}

function usageOf(data: Usage): ClaudeUsage | null {
  return data === "off" ? null : data;
}

// Module-level so that usePolled's load stays the same function between renders.
function loadUsage(signal: AbortSignal): Promise<Answer> {
  return fetchClaudeUsage({ granularity: "auto" }, signal).then(
    (usage): Answer => ({ usage }),
    (error: unknown): Answer => {
      if (error instanceof UsageNotEnabled) return "off";
      throw error;
    },
  );
}

function Periods({ usage }: { usage: ClaudeUsage }) {
  const rows: [string, UsageHeadline][] = [
    ["This hour", usage.headlines.this_hour],
    ["This week", usage.headlines.this_week],
    ["This month", usage.headlines.this_month],
  ];
  return (
    <section aria-label="Claude usage">
      <h2 className="cu-title">Claude usage</h2>
      <ul className="cu-rows">
        {rows.map(([label, h]) => (
          <li key={label} className="cu-row">
            <span className="cu-key">{label}</span>
            <span className="cu-num">{formatTokens(h.tokens)}</span>
            <span className="cu-num">≈ {money(h.estimated_cost_usd)}</span>
          </li>
        ))}
      </ul>
      <p>
        <a href={sectionHref("claude-usage")}>All details</a>
      </p>
    </section>
  );
}

function Full({ data }: ViewProps<Usage>) {
  return (
    <Fold title="Claude usage">
      <ClaudeUsageCard preloaded={usageOf(data)} />
    </Fold>
  );
}

export default defineSection<Usage>({
  use: () => {
    const answer = usePolled(loadUsage, DEV_POLL_MS);
    const data: Usage | null = answer === null ? null : answer === "off" ? "off" : answer.usage;
    return { data, relevant: data !== null && data !== "off" };
  },
  Mini: ({ data }: ViewProps<Usage>) => {
    const usage = usageOf(data);
    if (!usage) return null;
    const week = usage.headlines.this_week;
    return (
      <section className="mini-section" aria-label="Claude usage">
        <h2 className="mini-title">Claude usage</h2>
        <p className="mini-line">
          {formatTokens(week.tokens)} {week.tokens === 1 ? "token" : "tokens"} this week
        </p>
        <p className="mini-line">
          ≈ {money(week.estimated_cost_usd)} estimate, {versus(week.change_tokens_pct, "last week")}
        </p>
      </section>
    );
  },
  Medium: ({ data }: ViewProps<Usage>) => {
    const usage = usageOf(data);
    return usage ? <Periods usage={usage} /> : null;
  },
  Full,
});
