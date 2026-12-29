import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isPrivateCard } from "../sensitivity";
import { GUEST_POLL_MS, useGuestActive } from "./useGuest";

/** As the pages read it: guest is on until the hub says otherwise, and private cards are hidden. */
function useGuest(): { guestOn: boolean; shown: (id: string) => boolean } {
  const [active] = useGuestActive();
  const guestOn = active ?? true;
  return { guestOn, shown: (id) => !(guestOn && isPrivateCard(id)) };
}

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

describe("the answer kept between pages", () => {
  afterEach(() => vi.useRealTimers());

  const clock = () => vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-29T09:00:00Z") });
  const silent = () => vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));

  async function visit(active: boolean) {
    answer(active);
    const first = renderHook(() => useGuestActive());
    await waitFor(() => expect(first.result.current[0]).toBe(active));
    return first;
  }

  it("is where the next page starts while it is younger than a poll", async () => {
    clock();
    (await visit(false)).unmount();
    vi.setSystemTime(Date.now() + GUEST_POLL_MS - 1);
    silent();
    expect(renderHook(() => useGuest()).result.current.guestOn).toBe(false);
  });

  it("counts as unknown once it is a poll old", async () => {
    clock();
    (await visit(false)).unmount();
    vi.setSystemTime(Date.now() + GUEST_POLL_MS);
    silent();
    expect(renderHook(() => useGuestActive()).result.current[0]).toBeNull();
  });

  it("is what a toggle said, and an older request does not undo it", async () => {
    let late: ((r: Response) => void) | undefined;
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (late = resolve))));
    const other = renderHook(() => useGuestActive());
    const slow = late!;
    const toggled = renderHook(() => useGuestActive());
    act(() => toggled.result.current[1](true));
    await act(async () => slow(new Response(JSON.stringify({ active: false, reason: null, until: null }))));
    expect(other.result.current[0]).toBe(false);
    silent();
    expect(renderHook(() => useGuestActive()).result.current[0]).toBe(true);
  });

  it("is forgotten when a poll fails after the change of page", async () => {
    (await visit(false)).unmount();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 500 })));
    const second = renderHook(() => useGuest());
    expect(second.result.current.guestOn).toBe(false);
    await waitFor(() => expect(second.result.current.guestOn).toBe(true));
    second.unmount();
    silent();
    expect(renderHook(() => useGuestActive()).result.current[0]).toBeNull();
  });
});
