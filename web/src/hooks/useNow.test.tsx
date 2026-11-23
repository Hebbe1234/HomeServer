import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useNow } from "./useNow";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-23T18:00:00Z"));
});
afterEach(() => vi.useRealTimers());

describe("useNow", () => {
  it("starts at the current time", () => {
    const { result } = renderHook(() => useNow());
    expect(result.current.toISOString()).toBe("2026-11-23T18:00:00.000Z");
  });

  it("ticks every 30 seconds by default", async () => {
    const { result } = renderHook(() => useNow());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(29_999);
    });
    expect(result.current.toISOString()).toBe("2026-11-23T18:00:00.000Z");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(result.current.toISOString()).toBe("2026-11-23T18:00:30.000Z");
  });

  it("uses an injected clock, so tests and screenshots can pin the time", async () => {
    let now = new Date("2026-01-01T10:00:00Z");
    const { result } = renderHook(() => useNow(1000, () => now));
    expect(result.current.toISOString()).toBe("2026-01-01T10:00:00.000Z");
    now = new Date("2026-01-01T10:05:00Z");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(result.current.toISOString()).toBe("2026-01-01T10:05:00.000Z");
  });

  it("stops ticking after unmount", async () => {
    const clock = vi.fn(() => new Date());
    const { unmount } = renderHook(() => useNow(1000, clock));
    const before = clock.mock.calls.length;
    unmount();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(clock.mock.calls.length).toBe(before);
  });
});
