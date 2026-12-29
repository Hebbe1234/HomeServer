import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import EnginePage from "./EnginePage";

type Ev = { id: string; at: string; kind: string; label: string; detail: string; ok: boolean };
const ev = (id: string, label: string): Ev => ({ id, at: "2026-12-29T10:00:00Z", kind: "source_run", label, detail: "3 records", ok: true });

let events: Ev[];
let lamps: unknown;
let calls: string[];

function mockHub() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      calls.push(url);
      const body = url.startsWith("/engine/events") ? { events: events } : lamps;
      return Promise.resolve(new Response(JSON.stringify(body)));
    }),
  );
}

function reducedMotion(on: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("reduce"), media: q, addEventListener() {}, removeEventListener() {} }));
}

const feedCalls = () => calls.filter((c) => c.startsWith("/engine/events")).length;

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  vi.setSystemTime(new Date(2026, 11, 29, 14, 0, 0));
  events = [ev("2", "Weather"), ev("1", "Todoist")];
  lamps = {
    sources: [
      { name: "weather", state: "up", last_ok_at: "2026-12-29T09:55:00Z" },
      { name: "fuel", state: "failing", last_ok_at: null },
    ],
    vitals: { disk_free_gb: 120.5, mem_used_pct: 41, load1: 0.5 },
    next_run: { source: "weather", at: "2026-12-29T14:05:00Z" },
  };
  reducedMotion(false);
  mockHub();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("EnginePage", () => {
  it("renders the feed, the lamps with state classes, vitals and the next run", async () => {
    render(<EnginePage />);
    await flush();
    expect(screen.getByText("Weather")).toBeInTheDocument();
    expect(screen.getByText("Todoist")).toBeInTheDocument();
    expect(screen.getByTestId("lamp-weather")).toHaveClass("engine-lamp-up");
    expect(screen.getByTestId("lamp-fuel")).toHaveClass("engine-lamp-failing");
    expect(screen.getByText(/120\.5 GB/)).toBeInTheDocument();
    expect(screen.getByText(/Next run: weather/)).toBeInTheDocument();
  });

  it("shows new rows after a 5 s poll and keeps the last 100", async () => {
    render(<EnginePage />);
    await flush();
    events = Array.from({ length: 120 }, (_, i) => ev(`n${i}`, `Row ${i}`));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(screen.getByText("Row 0")).toBeInTheDocument();
    expect(screen.queryByText("Row 110")).not.toBeInTheDocument();
    expect(document.querySelectorAll(".engine-row").length).toBe(100);
  });

  it("slides new rows in unless reduced motion is on", async () => {
    render(<EnginePage />);
    await flush();
    expect(document.querySelector(".engine-row-new")).toBeNull();
    events = [ev("3", "Fresh"), ...events];
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(screen.getByText("Fresh").closest(".engine-row")).toHaveClass("engine-row-new");
  });

  it("does not animate with prefers-reduced-motion", async () => {
    reducedMotion(true);
    render(<EnginePage />);
    await flush();
    events = [ev("3", "Fresh"), ...events];
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(screen.getByText("Fresh").closest(".engine-row")).not.toHaveClass("engine-row-new");
  });

  it("dims and polls every 15 s after midnight", async () => {
    vi.setSystemTime(new Date(2026, 11, 30, 0, 30, 0));
    const { container } = render(<EnginePage />);
    await flush();
    expect(container.querySelector(".engine-page")).toHaveClass("engine-night");
    const before = feedCalls();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(feedCalls()).toBe(before);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(feedCalls()).toBe(before + 1);
  });

  it("is not dimmed in the daytime", async () => {
    const { container } = render(<EnginePage />);
    await flush();
    expect(container.querySelector(".engine-page")).not.toHaveClass("engine-night");
  });

  it("pauses polling while the tab is hidden", async () => {
    render(<EnginePage />);
    await flush();
    let hidden = true;
    Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
    const before = feedCalls();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20_000);
    });
    expect(feedCalls()).toBe(before);
    hidden = false;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(feedCalls()).toBe(before + 1);
    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
  });

  it("renders no rows or lamps when both endpoints are empty", async () => {
    events = [];
    lamps = { sources: [], vitals: null, next_run: null };
    render(<EnginePage />);
    await flush();
    expect(document.querySelectorAll(".engine-row").length).toBe(0);
    expect(document.querySelectorAll(".engine-lamp").length).toBe(0);
    expect(screen.queryByText(/Next run/)).not.toBeInTheDocument();
  });
});
