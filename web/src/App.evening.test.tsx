import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import App from "./App";
import { loadSections } from "./sections/loadSections";

const TRIAGE = {
  tasks: [{ id: "1", content: "Fix bike", due: "2026-11-20", priority: 1, labels: [], suggested: "2026-12-03" }],
  shortcuts: { tomorrow: "2026-12-02", weekend: "2026-12-05", next_week: "2026-12-07" },
  stale: false,
  trigger_time: "16:30",
  tomorrow_first: null,
};

beforeAll(loadSections, 60_000);
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
  window.location.hash = "";
});

describe("evening triage with guests", () => {
  it("waits for the guests to leave, and still opens that evening", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 11, 1, 16, 30));
    let guest = true;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/guest-mode") return Promise.resolve(new Response(JSON.stringify({ active: guest, reason: null, until: null })));
        if (url === "/tasks/triage") return Promise.resolve(new Response(JSON.stringify(TRIAGE)));
        return new Promise(() => {});
      }),
    );
    window.location.hash = "";
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(5_000));
    expect(window.location.hash).not.toBe("#/triage");
    expect(localStorage.getItem("triage-auto-opened")).toBeNull();
    guest = false;
    await act(() => vi.advanceTimersByTimeAsync(30 * 60_000));
    expect(window.location.hash).toBe("#/triage");
    expect(localStorage.getItem("triage-auto-opened")).toBe("2026-12-01");
  });
});
