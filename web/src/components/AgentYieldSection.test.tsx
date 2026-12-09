import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AgentYieldSection } from "./AgentYieldSection";

const NOTE = "Approximate: tokens are apportioned from hourly usage.";
const row = {
  agent: "autopilot",
  runs: 12,
  tokens: 4_100_000,
  merged_prs: 3,
  closed_issues: 2,
  created_issues: 0,
  tokens_per_merged_pr: 1_366_667,
  idle_burn_runs: 2,
};

function serve(body: unknown, status = 200) {
  const fn = vi.fn<(url: string) => Promise<Response>>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}
afterEach(() => vi.unstubAllGlobals());

describe("AgentYieldSection", () => {
  it("renders a row per agent with the approximate note", async () => {
    const fn = serve({ approximate: true, note: NOTE, agents: [row, { ...row, agent: "ideas", tokens_per_merged_pr: null }] });
    render(<AgentYieldSection />);
    const autopilot = await screen.findByRole("row", { name: /autopilot/ });
    expect(autopilot.textContent).toContain("4.1M");
    expect(autopilot.textContent).toContain("1.4M");
    expect(screen.getByRole("row", { name: /ideas/ }).textContent).toContain("–");
    expect(screen.getByText(NOTE)).toBeInTheDocument();
    expect(fn.mock.calls[0]?.[0]).toBe("/agents/yield?days=28");
  });

  it("says there are no runs when the hub has none", async () => {
    serve({ approximate: true, note: NOTE, agents: [] });
    render(<AgentYieldSection />);
    expect(await screen.findByText("No agent runs yet")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says it could not load on an error", async () => {
    serve({}, 500);
    render(<AgentYieldSection />);
    expect(await screen.findByText("Agent yield could not be loaded")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("treats an unexpected body as an error", async () => {
    serve({ hello: 1 });
    render(<AgentYieldSection />);
    expect(await screen.findByText("Agent yield could not be loaded")).toBeInTheDocument();
  });
});
