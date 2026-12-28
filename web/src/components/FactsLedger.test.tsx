import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import FactsLedger from "./FactsLedger";

const fact = (key: string, over = {}) => ({
  key,
  label: `Fact ${key}`,
  where: "env",
  where_detail: "",
  settings: ["home_lat"],
  dependents: ["weather", "sky"],
  review_interval_days: 365,
  last_confirmed_at: "2026-06-01T10:00:00+00:00",
  due_at: "2027-06-01T10:00:00+00:00",
  due: false,
  values: ["home_lat: 55.68"],
  ...over,
});

function install(facts: unknown[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ facts, due_count: 0 }))),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("FactsLedger", () => {
  it("lists every fact with where it lives, last confirmed and dependents", async () => {
    install([
      fact("a", { last_confirmed_at: null, due_at: null, due: true, where: "code", where_detail: "homeserver.daykind" }),
      fact("b"),
    ]);
    render(<FactsLedger />);
    expect(await screen.findByRole("heading", { name: "What the hub believes" })).toBeInTheDocument();
    expect(screen.getByText("Fact a")).toBeInTheDocument();
    expect(screen.getByText("Fact b")).toBeInTheDocument();
    expect(screen.getByText(/homeserver\.daykind/)).toBeInTheDocument();
    expect(screen.getByText(/never confirmed/i)).toBeInTheDocument();
    expect(screen.getAllByText(/weather, sky/)).toHaveLength(2);
    expect(screen.getByText(/confirmed 2026-06-01/i)).toBeInTheDocument();
    expect(screen.getAllByText(/due for a check|all confirmed/i).length).toBeGreaterThan(0);
  });

  it("shows what the hub currently believes for each fact", async () => {
    install([fact("a", { values: ["home_lat: 55.68", "home_lon: 12.57"] }), fact("b", { values: [] })]);
    render(<FactsLedger />);
    expect(await screen.findByText("home_lat: 55.68")).toBeInTheDocument();
    expect(screen.getByText("home_lon: 12.57")).toBeInTheDocument();
    expect(screen.getByText(/not shown here/i)).toBeInTheDocument();
  });

  it("Confirm marks a fact as still true and refreshes the row", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        if (init?.method === "POST") return new Response("{}");
        const confirmed = calls.some((c) => c.startsWith("POST"));
        return new Response(
          JSON.stringify({
            facts: [fact("a", confirmed ? {} : { last_confirmed_at: null, due_at: null, due: true })],
            due_count: confirmed ? 0 : 1,
          }),
        );
      }),
    );
    render(<FactsLedger />);
    await userEvent.click(await screen.findByRole("button", { name: /confirm fact a/i }));
    await waitFor(() => expect(calls).toContain("POST /facts/a/confirm"));
    expect(await screen.findByText(/confirmed 2026-06-01/i)).toBeInTheDocument();
    expect(screen.queryByText(/never confirmed/i)).toBeNull();
  });

  it("stays hidden when the hub has no ledger", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 })));
    const { container } = render(<FactsLedger />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
