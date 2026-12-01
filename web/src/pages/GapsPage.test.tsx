import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Gaps } from "../api/gaps";
import GapsPage from "./GapsPage";

function hours(state: "complete" | "missing"): ("complete" | "missing")[] {
  return Array.from({ length: 24 }, () => state);
}

const GAPS: Gaps = {
  days: 3,
  sources: [
    {
      source: "weather",
      replayable: true,
      counts: { complete: 2, missing: 1 },
      days: [
        { day: "2026-11-29", state: "complete", ok_runs: 24, expected_runs: 24, hours: null },
        { day: "2026-11-30", state: "missing", ok_runs: 0, expected_runs: 24, hours: null },
        { day: "2026-12-01", state: "unknown", ok_runs: 0, expected_runs: 2, hours: null },
      ],
    },
    {
      source: "server",
      replayable: false,
      counts: { permanent: 1 },
      days: [
        { day: "2026-11-30", state: "permanent", ok_runs: 100, expected_runs: 288, hours: hours("missing") },
      ],
    },
  ],
};

function serve(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, json: async () => body }));
}

beforeEach(() => vi.stubGlobal("fetch", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("GapsPage", () => {
  it("asks for 90 days and draws a row per source with a cell per day", async () => {
    serve(GAPS);
    render(<GapsPage />);
    expect(await screen.findByRole("group", { name: "weather" })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/sources/gaps?days=90", expect.anything());
    expect(screen.getAllByRole("button", { name: /^weather, / })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: /^server, / })).toHaveLength(1);
  });

  it("gives every cell a tooltip with the state, date and run counts", async () => {
    serve(GAPS);
    render(<GapsPage />);
    const cell = await screen.findByRole("button", { name: /weather, 2026-11-29/ });
    expect(cell).toHaveAttribute("title", "weather, 2026-11-29: complete, 24 of 24 runs");
  });

  it("shows the state as a symbol as well as a colour", async () => {
    serve(GAPS);
    render(<GapsPage />);
    const missing = await screen.findByRole("button", { name: /weather, 2026-11-30/ });
    expect(missing).toHaveTextContent("✕");
    expect(missing).toHaveClass("gap-missing");
    expect(screen.getByRole("button", { name: /weather, 2026-11-29/ })).toHaveTextContent("✓");
    expect(screen.getByRole("button", { name: /server, 2026-11-30/ })).toHaveTextContent("■");
    expect(screen.getByRole("button", { name: /weather, 2026-12-01/ })).toHaveTextContent("?");
  });

  it("shows the hours of a dense source's day on tap", async () => {
    serve(GAPS);
    render(<GapsPage />);
    expect(screen.queryByLabelText("Hours")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /server, 2026-11-30/ }));
    const hoursBox = screen.getByLabelText("Hours");
    expect(hoursBox.children).toHaveLength(24);
    expect(screen.getByLabelText("Day details")).toHaveTextContent("server, 2026-11-30: permanent gap");
  });

  it("shows no hourly strip for a source without hourly detail", async () => {
    serve(GAPS);
    render(<GapsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /weather, 2026-11-30/ }));
    expect(screen.getByLabelText("Day details")).toBeInTheDocument();
    expect(screen.queryByLabelText("Hours")).toBeNull();
  });

  it("says so when the hub cannot be reached", async () => {
    serve({}, false);
    render(<GapsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Data completeness");
  });
});
