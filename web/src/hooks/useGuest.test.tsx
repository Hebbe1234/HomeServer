import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useGuest } from "./useGuest";

afterEach(() => vi.unstubAllGlobals());

function answer(active: boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ active, reason: null, until: null }))),
  );
}

describe("useGuest", () => {
  it("fails closed until the first answer arrives", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    const { result } = renderHook(() => useGuest());
    expect(result.current.guestOn).toBe(true);
    expect(result.current.shown("budget")).toBe(false);
    expect(result.current.shown("clock")).toBe(true);
  });

  it("shows private cards once the hub says guest mode is off", async () => {
    answer(false);
    const { result } = renderHook(() => useGuest());
    await waitFor(() => expect(result.current.guestOn).toBe(false));
    expect(result.current.shown("budget")).toBe(true);
  });

  it("stays on when the hub says guest mode is on", async () => {
    answer(true);
    const { result } = renderHook(() => useGuest());
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(result.current.guestOn).toBe(true);
    expect(result.current.shown("budget")).toBe(false);
  });

  it("stays on when the request fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 500 })));
    const { result } = renderHook(() => useGuest());
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(result.current.guestOn).toBe(true);
  });
});

describe("useGuest re-checking", () => {
  afterEach(() => vi.useRealTimers());

  function sequence(...steps: (boolean | "fail")[]) {
    let i = 0;
    const fn = vi.fn(async () => {
      const step = steps[Math.min(i++, steps.length - 1)];
      if (step === "fail") return new Response("no", { status: 500 });
      return new Response(JSON.stringify({ active: step, reason: null, until: null }));
    });
    vi.stubGlobal("fetch", fn);
    return fn;
  }

  it("turns on later when a calendar window starts", async () => {
    vi.useFakeTimers();
    sequence(false, true);
    const { result } = renderHook(() => useGuest());
    await act(async () => {});
    expect(result.current.guestOn).toBe(false);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(result.current.guestOn).toBe(true);
  });

  it("turns on when the page becomes visible again", async () => {
    vi.useFakeTimers();
    sequence(false, true);
    const { result } = renderHook(() => useGuest());
    await act(async () => {});
    expect(result.current.guestOn).toBe(false);
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.guestOn).toBe(true);
  });

  it("fails closed on a failed poll and opens again on a later good answer", async () => {
    vi.useFakeTimers();
    sequence(false, "fail", false);
    const { result } = renderHook(() => useGuest());
    await act(async () => {});
    expect(result.current.guestOn).toBe(false);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(result.current.guestOn).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(result.current.guestOn).toBe(false);
  });

  it("stops polling and aborts on unmount", async () => {
    vi.useFakeTimers();
    const fn = sequence(false);
    const { unmount } = renderHook(() => useGuest());
    await act(async () => {});
    const signal = (fn.mock.calls[0] as unknown as [string, RequestInit])[1].signal as AbortSignal;
    unmount();
    expect(signal.aborted).toBe(true);
    const calls = fn.mock.calls.length;
    await vi.advanceTimersByTimeAsync(120_000);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(fn.mock.calls.length).toBe(calls);
  });
});
