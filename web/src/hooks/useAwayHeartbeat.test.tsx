import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetSession } from "../api/awaySession";
import { useAwayHeartbeat } from "./useAwayHeartbeat";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-11T10:00:00Z"));
  resetSession();
  localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  localStorage.clear();
  resetSession();
});

describe("useAwayHeartbeat", () => {
  it("stamps the browser as in use and keeps stamping while mounted", () => {
    const { unmount } = renderHook(() => useAwayHeartbeat());
    expect(localStorage.getItem("night-shift-last-active")).toBe("2026-12-11T10:00:00.000Z");
    vi.advanceTimersByTime(60_000);
    expect(localStorage.getItem("night-shift-last-active")).toBe("2026-12-11T10:01:00.000Z");
    unmount();
    vi.advanceTimersByTime(120_000);
    expect(localStorage.getItem("night-shift-last-active")).toBe("2026-12-11T10:01:00.000Z");
  });
});
