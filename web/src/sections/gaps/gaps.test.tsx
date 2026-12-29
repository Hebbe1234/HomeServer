import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Gaps } from "../../api/gaps";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { gapsCatalog } from "./catalog";
import { GapsNotice } from "../notices";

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

function serve(body: unknown, status = 200) {
  return fakeHub({ "/sources/gaps": () => json(body, status) });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function show(view: View = "full") {
  const result = await renderWith(
    gapsCatalog,
    <PageData needsToday={false}>
      <GapsNotice />
      <SectionHost meta={gapsCatalog[0]!} view={view} always={false} />
    </PageData>,
  );
  await settle();
  await settle();
  return result;
}

describe("the data completeness section", () => {
  it("asks for 90 days and draws a row per source with a cell per day", async () => {
    const hub = serve(GAPS);
    await show();
    expect(screen.getByRole("group", { name: "weather" })).toBeInTheDocument();
    expect(hub).toHaveBeenCalledWith("/sources/gaps?days=90", expect.anything());
    expect(calls(hub, "/sources/gaps")).toBe(1);
    expect(screen.getAllByRole("button", { name: /^weather, / })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: /^server, / })).toHaveLength(1);
  });

  it("gives every cell a tooltip with the state, date and run counts", async () => {
    serve(GAPS);
    await show();
    const cell = screen.getByRole("button", { name: /weather, 2026-11-29/ });
    expect(cell).toHaveAttribute("title", "weather, 2026-11-29: complete, 24 of 24 runs");
  });

  it("shows the state as a symbol as well as a colour", async () => {
    serve(GAPS);
    await show();
    const missing = screen.getByRole("button", { name: /weather, 2026-11-30/ });
    expect(missing).toHaveTextContent("✕");
    expect(missing).toHaveClass("gap-missing");
    expect(screen.getByRole("button", { name: /weather, 2026-11-29/ })).toHaveTextContent("✓");
    expect(screen.getByRole("button", { name: /server, 2026-11-30/ })).toHaveTextContent("■");
    expect(screen.getByRole("button", { name: /weather, 2026-12-01/ })).toHaveTextContent("?");
  });

  it("shows the hours of a dense source's day on tap", async () => {
    serve(GAPS);
    await show();
    expect(screen.queryByLabelText("Hours")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /server, 2026-11-30/ }));
    expect(screen.getByLabelText("Hours").children).toHaveLength(24);
    expect(screen.getByLabelText("Day details")).toHaveTextContent("server, 2026-11-30: permanent gap");
  });

  it("shows no hourly strip for a source without hourly detail", async () => {
    serve(GAPS);
    await show();
    fireEvent.click(screen.getByRole("button", { name: /weather, 2026-11-30/ }));
    expect(screen.getByLabelText("Day details")).toBeInTheDocument();
    expect(screen.queryByLabelText("Hours")).toBeNull();
  });

  it("draws a mini view of two lines, and the medium view like the full one", async () => {
    serve(GAPS);
    await show("mini");
    const region = screen.getByRole("region", { name: "Data completeness" });
    expect(region).toHaveTextContent("2 sources over 3 days");
    expect(region).toHaveTextContent("Missing days in 1: weather");
    expect(region.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
    cleanup();
    await show("medium");
    expect(screen.getByRole("group", { name: "weather" })).toBeInTheDocument();
  });

  it("says so when the hub cannot be reached, and draws nothing", async () => {
    serve({}, 500);
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Data completeness");
      cleanup();
    }
  });

  it("draws nothing without scheduled sources, and the page says so", async () => {
    serve({ days: 90, sources: [] });
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByText("No scheduled sources")).toBeInTheDocument();
      cleanup();
    }
  });

  it("is public, and on the Data completeness page", () => {
    expect(gapsCatalog.every((m) => !m.private && m.area === "gaps")).toBe(true);
  });

  it("has no fixed element ids", async () => {
    serve(GAPS);
    const { container } = await show();
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("a mini with many sources behind", () => {
  it("names two and counts the rest, and says one day", async () => {
    const source = (name: string) => ({ ...GAPS.sources[0]!, source: name });
    serve({ days: 1, sources: [source("a"), source("b"), source("c"), source("d")] });
    await show("mini");
    expect(screen.getByText("4 sources over 1 day")).toBeInTheDocument();
    expect(screen.getByText("Missing days in 4: a, b +2 more")).toBeInTheDocument();
  });
});
