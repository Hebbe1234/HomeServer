import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useNow } from "./useNow";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-23T12:59:30Z"));
});
afterEach(() => vi.useRealTimers());

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("useNow", () => {
  it("starts at the current time", () => {
    const { result } = renderHook(() => useNow());
    expect(result.current.toISOString()).toBe("2026-11-23T12:59:30.000Z");
  });

  it("changes when the minute changes, not 30 seconds late", async () => {
    const { result } = renderHook(() => useNow());
    await advance(29_000);
    expect(result.current.getUTCMinutes()).toBe(59); // 12:59:59
    await advance(1_100);
    expect(result.current.getUTCHours()).toBe(13);
    expect(result.current.getUTCMinutes()).toBe(0); // 13:00:00 and a bit
  });

  it("keeps changing on every minute after that", async () => {
    const { result } = renderHook(() => useNow());
    await advance(31_000);
    expect(result.current.getUTCMinutes()).toBe(0);
    await advance(60_000);
    expect(result.current.getUTCMinutes()).toBe(1);
    await advance(60_000);
    expect(result.current.getUTCMinutes()).toBe(2);
  });

  it("does not rerender in between minutes", async () => {
    let renders = 0;
    renderHook(() => {
      renders += 1;
      return useNow();
    });
    const before = renders;
    await advance(29_000);
    expect(renders).toBe(before);
  });

  it("crosses midnight: 23:59 becomes 00:00 on the next date", async () => {
    vi.setSystemTime(new Date("2026-11-23T23:59:40Z"));
    const { result } = renderHook(() => useNow());
    await advance(21_000);
    expect(result.current.toISOString().slice(0, 16)).toBe("2026-11-24T00:00");
  });

  it("reads the clock again when the tab becomes visible, so a sleeping tablet catches up", async () => {
    const { result } = renderHook(() => useNow());
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    vi.setSystemTime(new Date("2026-11-23T15:10:20Z")); // time passed while the tab slept
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.toISOString()).toBe("2026-11-23T12:59:30.000Z"); // still hidden: no work
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.toISOString()).toBe("2026-11-23T15:10:20.000Z");
  });

  it("uses an injected clock, so tests and screenshots can pin the time", async () => {
    let now = new Date("2026-01-01T10:00:30Z");
    const { result } = renderHook(() => useNow(() => now));
    expect(result.current.toISOString()).toBe("2026-01-01T10:00:30.000Z");
    now = new Date("2026-01-01T10:05:00Z");
    await advance(31_000);
    expect(result.current.toISOString()).toBe("2026-01-01T10:05:00.000Z");
  });

  it("stops after unmount", async () => {
    const clock = vi.fn(() => new Date());
    const { unmount } = renderHook(() => useNow(clock));
    const before = clock.mock.calls.length;
    unmount();
    await advance(180_000);
    expect(clock.mock.calls.length).toBe(before);
  });
});
