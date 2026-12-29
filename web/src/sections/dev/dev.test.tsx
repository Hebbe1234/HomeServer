import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ClaudeUsage, UsageHeadline, UsageTotals } from "../../api/claudeUsage";
import type { DevActivity, DevActivityDay } from "../../api/devActivity";
import { AgentYieldSection as AgentYieldCard } from "../../components/AgentYieldSection";
import { ClaudeUsageSection as ClaudeUsageCard } from "../../components/ClaudeUsageSection";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { devCatalog } from "./catalog";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const metaOf = (id: string) => {
  const found = devCatalog.find((m) => m.id === id);
  if (!found) throw new Error(`no ${id}`);
  return found;
};

async function show(ids: string[], view: View, always = false) {
  return renderWith(
    devCatalog,
    <PageData needsToday={false}>
      {ids.map((id) => (
        <SectionHost key={id} meta={metaOf(id)} view={view} always={always} />
      ))}
    </PageData>,
  );
}

const day = (n: number, over: Partial<DevActivityDay> = {}): DevActivityDay => ({
  day: `2026-12-${String(n).padStart(2, "0")}`,
  backlog: 48 - (n - 22),
  ideas: 7,
  merged_24h: 2,
  merged_total: 400 + n,
  ...over,
});

/** Eight days: backlog falls from 48 to 41 over seven days; two merged a day. */
function activity(over: Partial<DevActivity> = {}): DevActivity {
  return {
    backlog: 41,
    ideas: 7,
    merged_24h: 12,
    merged_total: 422,
    as_of: new Date(Date.now() - 5.5 * 60_000).toISOString(),
    stale: false,
    history: [22, 23, 24, 25, 26, 27, 28, 29].map((n) => day(n)),
    ...over,
  };
}

const totals: UsageTotals = {
  input_tokens: 1,
  output_tokens: 1,
  cache_read_tokens: 1,
  cache_write_tokens: 1,
  total_tokens: 1200,
  estimated_cost_usd: 3.4,
  cost_estimated: true,
};
const headline = (tokens: number, change: number | null): UsageHeadline => ({
  period_start: "2026-12-28T00:00:00+01:00",
  tokens,
  estimated_cost_usd: 3.4,
  previous_tokens: 1000,
  previous_estimated_cost_usd: 3,
  change_tokens_pct: change,
  change_cost_pct: change,
});
const usage: ClaudeUsage = {
  granularity: "auto",
  start: "2026-12-01T00:00:00+01:00",
  end: "2026-12-29T00:00:00+01:00",
  buckets: [{ ...totals, start: "2026-12-28T00:00:00+01:00", end: "2026-12-29T00:00:00+01:00" }],
  totals,
  by_model: [{ ...totals, key: "opus" }],
  by_project: [{ ...totals, key: "HomeServer" }],
  by_token_kind: [{ kind: "input", tokens: 1, estimated_cost_usd: 0.1 }],
  headlines: {
    this_hour: headline(120, 5),
    this_week: headline(1_234_000, 12),
    this_month: headline(9_800_000, null),
  },
};

const agent = (name: string, runs: number, merged: number) => ({
  agent: name,
  runs,
  tokens: 4_100_000,
  merged_prs: merged,
  closed_issues: 1,
  created_issues: 0,
  tokens_per_merged_pr: null,
  idle_burn_runs: 0,
});
const yieldBody = { approximate: true, note: "Approximate.", agents: [agent("autopilot", 30, 6), agent("ideas", 10, 3)] };

describe("dev-counts", () => {
  it("mini shows backlog and merged in the last 24 hours", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-counts"], "mini");
    expect(await screen.findByText("Backlog 41")).toBeInTheDocument();
    expect(screen.getByText("Merged, 24 h 12")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Dev counts" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Dev counts" })).toBeInTheDocument();
  });

  it("medium is the row of four numbers", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-counts"], "medium");
    const counts = await screen.findByRole("region", { name: "Counts" });
    expect(counts).toHaveTextContent("Backlog");
    expect(counts).toHaveTextContent("Merged, total");
    expect(screen.getByText("422")).toBeInTheDocument();
    expect(screen.queryByText(/Updated/)).toBeNull();
  });

  it("full adds the age of the data at the bottom", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-counts"], "full");
    expect(await screen.findByText("Updated 5 min ago")).toHaveClass("source-updated");
    expect(screen.queryByText("This data is out of date.")).toBeNull();
  });

  it("full warns when the data is stale", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ stale: true })) });
    await show(["dev-counts"], "full");
    expect(await screen.findByText("This data is out of date.")).toHaveClass("source-stale");
  });

  it("shows no data yet and dashes when the hub cannot be reached", async () => {
    fakeHub({ "/dev-activity": () => json({}, 500) });
    await show(["dev-counts"], "mini", true);
    expect(await screen.findByText("No data yet")).toBeInTheDocument();
  });

  it("dashes a missing count", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ backlog: null })) });
    await show(["dev-counts"], "mini");
    expect(await screen.findByText("Backlog –")).toBeInTheDocument();
  });
});

describe("dev-history", () => {
  it("mini says how the backlog and merged PRs moved over the week", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-history"], "mini");
    expect(await screen.findByText("Backlog down 7 in 7 days")).toBeInTheDocument();
    // The running totals are 422 a week earlier and 429 now: seven merged, not the sum of the daily counts.
    expect(screen.getByText("Merged 7 in 7 days")).toBeInTheDocument();
  });

  it("mini sums the daily counts when a running total is missing", async () => {
    const history = [22, 23, 24, 25, 26, 27, 28, 29].map((n) => day(n, { merged_total: n === 29 ? null : day(n).merged_total }));
    fakeHub({ "/dev-activity": () => json(activity({ history })) });
    await show(["dev-history"], "mini");
    expect(await screen.findByText("Merged 14 in 7 days")).toBeInTheDocument();
  });

  it("mini matches the week earlier by date, and says the real number of days across a gap", async () => {
    // No entry for the 22nd: the earliest one (the 23rd) is the start, six days back.
    const history = [23, 24, 25, 27, 28, 29].map((n) => day(n));
    fakeHub({ "/dev-activity": () => json(activity({ history })) });
    await show(["dev-history"], "mini");
    expect(await screen.findByText("Backlog down 6 in 6 days")).toBeInTheDocument();
    expect(screen.getByText("Merged 6 in 6 days")).toBeInTheDocument();
  });

  it("mini finds the week earlier whatever order the history comes in", async () => {
    const history = [22, 23, 24, 25, 26, 27, 28, 29].map((n) => day(n)).reverse();
    fakeHub({ "/dev-activity": () => json(activity({ history })) });
    await show(["dev-history"], "mini");
    expect(await screen.findByText("Backlog down 7 in 7 days")).toBeInTheDocument();
    expect(screen.getByText("Merged 7 in 7 days")).toBeInTheDocument();
  });

  it("mini says backlog is up or unchanged", async () => {
    const history = [22, 23, 24, 25, 26, 27, 28, 29].map((n) => day(n, { backlog: 40 + (n - 22) }));
    fakeHub({ "/dev-activity": () => json(activity({ history })) });
    await show(["dev-history"], "mini");
    expect(await screen.findByText("Backlog up 7 in 7 days")).toBeInTheDocument();
  });

  it("mini says it is collecting data with fewer than two days", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ history: [day(29)] })) });
    await show(["dev-history"], "mini");
    expect(await screen.findByText("Collecting data")).toBeInTheDocument();
  });

  it("medium is the chart alone", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    const { container } = await show(["dev-history"], "medium");
    expect(await screen.findByRole("img", { name: /Backlog, ideas and merged/ })).toBeInTheDocument();
    expect(container.querySelector("details")).toBeNull();
  });

  it("full folds both charts under Daily history", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    const { container } = await show(["dev-history"], "full");
    const heading = await screen.findByRole("heading", { name: "Daily history" });
    expect(heading.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("8 days")).toBeInTheDocument();
    expect(container.querySelectorAll("polyline")).toHaveLength(4);
  });

  it("full skips the total chart until two days carry a total", async () => {
    const history = [day(27, { merged_total: null }), day(28, { merged_total: null }), day(29)];
    fakeHub({ "/dev-activity": () => json(activity({ history })) });
    const { container } = await show(["dev-history"], "full");
    expect(await screen.findByRole("heading", { name: "Daily history" })).toBeInTheDocument();
    expect(container.querySelectorAll("polyline")).toHaveLength(3);
  });

  it("full says it is collecting data with no history", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ history: [] })) });
    const { container } = await show(["dev-history"], "full");
    expect(await screen.findByText("Collecting data")).toBeInTheDocument();
    expect(container.querySelector("svg")).toBeNull();
  });

  it("full names the running total chart with its period", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-history"], "full");
    expect(await screen.findByRole("img", { name: /merged.*total.*2026-12-22 to 2026-12-29/i })).toBeInTheDocument();
  });

  it("asks the hub once when both dev sections are on the page", async () => {
    const hub = fakeHub({ "/dev-activity": () => json(activity()) });
    await renderWith(
      devCatalog,
      <PageData needsToday={false}>
        <SectionHost meta={metaOf("dev-counts")} view="mini" always={false} />
        <SectionHost meta={metaOf("dev-history")} view="mini" always={false} />
      </PageData>,
    );
    expect(await screen.findByText("Backlog down 7 in 7 days")).toBeInTheDocument();
    expect(await screen.findByText("Backlog 41")).toBeInTheDocument();
    expect(calls(hub, "/dev-activity")).toBe(1);
  });
});

describe("refresh", () => {
  it("dev counts refetch every 15 minutes and keep the old data when a refetch fails", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      let fail = false;
      const hub = fakeHub({
        "/dev-activity": () => (fail ? json({}, 500) : json(activity())),
      });
      await show(["dev-counts"], "mini");
      expect(await screen.findByText("Backlog 41")).toBeInTheDocument();
      expect(calls(hub, "/dev-activity")).toBe(1);
      fail = true;
      await act(async () => {
        vi.advanceTimersByTime(15 * 60_000);
      });
      await settle();
      expect(calls(hub, "/dev-activity")).toBe(2);
      expect(screen.getByText("Backlog 41")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("refetches when the page becomes visible again", async () => {
    const hub = fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-counts"], "mini");
    expect(await screen.findByText("Backlog 41")).toBeInTheDocument();
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await settle();
    expect(calls(hub, "/dev-activity")).toBeGreaterThanOrEqual(2);
  });

  it("the full claude usage view asks once, from the section's own refresh", async () => {
    const hub = fakeHub({ "/claude-usage": () => json(usage) });
    await show(["claude-usage"], "full");
    expect((await screen.findAllByText("This week")).length).toBeGreaterThan(0);
    expect(calls(hub, "/claude-usage")).toBe(1);
  });

  it("the full agent yield view asks once, from the section's own refresh", async () => {
    const hub = fakeHub({ "/agents/yield": () => json(yieldBody) });
    await show(["agent-yield"], "full");
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(calls(hub, "/agents/yield")).toBe(1);
  });
});

describe("card with preloaded data", () => {
  it("claude usage shows the data it is given without asking, and still loads another period", async () => {
    const hub = fakeHub({ "/claude-usage": () => json(usage) });
    render(<ClaudeUsageCard preloaded={usage} />);
    expect(screen.getByText("1.2M")).toBeInTheDocument();
    expect(calls(hub, "/claude-usage")).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "Week" }));
    await settle();
    expect(calls(hub, "/claude-usage")).toBe(1);
  });

  it("agent yield shows the data it is given without asking", () => {
    const hub = fakeHub({ "/agents/yield": () => json(yieldBody) });
    render(<AgentYieldCard preloaded={yieldBody} />);
    expect(screen.getByRole("row", { name: /autopilot/ })).toBeInTheDocument();
    expect(calls(hub, "/agents/yield")).toBe(0);
  });
});

describe("claude-usage", () => {
  it("mini gives this week's tokens, the estimate and the change", async () => {
    fakeHub({ "/claude-usage": () => json(usage) });
    await show(["claude-usage"], "mini");
    expect(await screen.findByText("1.2M tokens this week")).toBeInTheDocument();
    expect(screen.getByText("≈ $3.40 estimate, ▲ 12% vs last week")).toBeInTheDocument();
  });

  it("mini says there is no earlier week to compare", async () => {
    fakeHub({ "/claude-usage": () => json({ ...usage, headlines: { ...usage.headlines, this_week: headline(5, null) } }) });
    await show(["claude-usage"], "mini");
    expect(await screen.findByText(/no previous period/)).toBeInTheDocument();
  });

  it("medium lists the hour, week and month", async () => {
    fakeHub({ "/claude-usage": () => json(usage) });
    await show(["claude-usage"], "medium");
    expect(await screen.findByText("This hour")).toBeInTheDocument();
    expect(screen.getByText("This week")).toBeInTheDocument();
    expect(screen.getByText("This month")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All details" })).toHaveAttribute("href", "#/x/claude-usage");
  });

  it("is not relevant when usage is not enabled", async () => {
    fakeHub({ "/claude-usage": () => json({}, 404) });
    await show(["claude-usage"], "mini", true);
    expect(await screen.findByText("Nothing right now")).toBeInTheDocument();
  });

  it("full is the folded usage section", async () => {
    fakeHub({ "/claude-usage": () => json(usage) });
    await show(["claude-usage"], "full");
    const heading = (await screen.findAllByRole("heading", { name: "Claude usage" }))[0];
    expect(heading?.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("This week")).toBeInTheDocument();
  });
});

describe("agent-yield", () => {
  it("mini gives the runs and merged PRs in total", async () => {
    fakeHub({ "/agents/yield": () => json(yieldBody) });
    await show(["agent-yield"], "mini");
    expect(await screen.findByText("40 runs in 4 weeks")).toBeInTheDocument();
    expect(screen.getByText("9 PRs merged in 4 weeks")).toBeInTheDocument();
  });

  it("medium gives a row per agent", async () => {
    fakeHub({ "/agents/yield": () => json(yieldBody) });
    await show(["agent-yield"], "medium");
    expect(await screen.findByText("autopilot")).toBeInTheDocument();
    expect(screen.getByText("30 runs")).toBeInTheDocument();
    expect(screen.getByText("6 PRs merged")).toBeInTheDocument();
    expect(screen.getByText("ideas")).toBeInTheDocument();
  });

  it("is not relevant without agent runs", async () => {
    fakeHub({ "/agents/yield": () => json({ approximate: true, note: "n", agents: [] }) });
    await show(["agent-yield"], "mini", true);
    expect(await screen.findByText("Nothing right now")).toBeInTheDocument();
  });

  it("full is the folded yield table", async () => {
    fakeHub({ "/agents/yield": () => json(yieldBody) });
    await show(["agent-yield"], "full");
    const heading = (await screen.findAllByRole("heading", { name: "Agent yield" }))[0];
    expect(heading?.closest("details")).not.toHaveAttribute("open");
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });
});

describe("dev catalog", () => {
  it("lists the four sections in order, all public, on the Dev page", () => {
    expect(devCatalog.map((m) => m.id)).toEqual(["dev-counts", "dev-history", "claude-usage", "agent-yield"]);
    for (const m of devCatalog) {
      expect(m.area).toBe("github");
      expect(m.private).toBe(false);
    }
  });
});

describe("stale data", () => {
  it("dev counts mini and medium say when the data is out of date", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ stale: true })) });
    await show(["dev-counts"], "mini");
    expect(await screen.findByText("Out of date")).toHaveClass("quiet-line");
  });

  it("dev counts medium says out of date", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ stale: true })) });
    await show(["dev-counts"], "medium");
    expect(await screen.findByText("Out of date")).toBeInTheDocument();
  });

  it("dev history mini, medium and full say out of date", async () => {
    fakeHub({ "/dev-activity": () => json(activity({ stale: true })) });
    const { unmount } = await show(["dev-history"], "mini");
    expect(await screen.findByText("Out of date")).toBeInTheDocument();
    unmount();
    cleanup();
    await show(["dev-history"], "medium");
    expect(await screen.findByText("Out of date")).toBeInTheDocument();
    cleanup();
    await show(["dev-history"], "full");
    expect(await screen.findByText("Out of date")).toBeInTheDocument();
  });

  it("says nothing about staleness when the data is fresh", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-counts"], "mini");
    expect(await screen.findByText("Backlog 41")).toBeInTheDocument();
    expect(screen.queryByText("Out of date")).toBeNull();
  });
});

describe("medium views have titles and links", () => {
  it("claude usage medium has a heading", async () => {
    fakeHub({ "/claude-usage": () => json(usage) });
    await show(["claude-usage"], "medium");
    expect(await screen.findByRole("heading", { name: "Claude usage" })).toBeInTheDocument();
  });

  it("agent yield medium has a heading with the period and a link to the full view", async () => {
    fakeHub({ "/agents/yield": () => json(yieldBody) });
    await show(["agent-yield"], "medium");
    expect(await screen.findByRole("heading", { name: "Agent yield, last 4 weeks" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All details" })).toHaveAttribute("href", "#/x/agent-yield");
  });

  it("dev history medium has a heading and a link to the full view", async () => {
    fakeHub({ "/dev-activity": () => json(activity()) });
    await show(["dev-history"], "medium");
    expect(await screen.findByRole("heading", { name: "Dev history" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All details" })).toHaveAttribute("href", "#/x/dev-history");
  });
});

describe("singular and plural", () => {
  const one = { ...yieldBody, agents: [agent("autopilot", 1, 1)] };

  it("mini reads one run and one PR", async () => {
    fakeHub({ "/agents/yield": () => json(one) });
    await show(["agent-yield"], "mini");
    expect(await screen.findByText("1 run in 4 weeks")).toBeInTheDocument();
    expect(screen.getByText("1 PR merged in 4 weeks")).toBeInTheDocument();
  });

  it("medium reads one run and one PR", async () => {
    fakeHub({ "/agents/yield": () => json(one) });
    await show(["agent-yield"], "medium");
    expect(await screen.findByText("1 run")).toBeInTheDocument();
    expect(screen.getByText("1 PR merged")).toBeInTheDocument();
  });
});

describe("seeded claude usage keeps the chart while another period loads", () => {
  it("does not blank the bars when the period changes away from the seed", async () => {
    let answer: (r: Response) => void = () => {};
    const hub = fakeHub({
      "/claude-usage": (url) =>
        url.includes("granularity=week")
          ? new Promise<Response>((resolve) => (answer = resolve))
          : json(usage),
    });
    render(<ClaudeUsageCard preloaded={usage} />);
    expect(screen.getByRole("group", { name: "Tokens per period" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Week" }));
    await settle();
    expect(calls(hub, "/claude-usage")).toBe(1);
    // Still loading: the seeded bars and headline stay on screen.
    expect(screen.getByRole("group", { name: "Tokens per period" })).toBeInTheDocument();
    expect(screen.getByTestId("cu-head-This week").textContent).toContain("1.2M");
    await act(async () => answer(json({ ...usage, granularity: "week" })));
    await settle();
    expect(calls(hub, "/claude-usage")).toBe(1);
  });
});
