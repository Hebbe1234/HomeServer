import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Today } from "../api/today";
import { useToday } from "./useToday";

function day(date: string, title = "Padel"): Today {
  return {
    date,
    in_window: true,
    items: [
      { kind: "event", id: title, title, group: "timed", start: null, end: null, priority: null, state: null },
    ],
    tomorrow_preview: [],
    weather: null,
    sources: {
      weather: { available: false, as_of: null, stale: false },
      todoist: { available: false, as_of: null, stale: false },
      gcal: { available: true, as_of: null, stale: false },
    },
  };
}

type Answer = Today | Error;
let answers: Answer[];
let calls: string[];

function respond(url: string): Promise<Response> {
  calls.push(url);
  const next = answers.length > 1 ? answers.shift()! : answers[0]!;
  return next instanceof Error
    ? Promise.reject(next)
    : Promise.resolve(new Response(JSON.stringify(next)));
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-23T18:00:00Z"));
  calls = [];
  answers = [day("2026-11-23")];
  vi.stubGlobal("fetch", vi.fn((url: string) => respond(url)));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function settle() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("useToday", () => {
  it("starts loading and then has the day", async () => {
    const { result } = renderHook(() => useToday());
    expect(result.current.loading).toBe(true);
    expect(result.current.data).toBeNull();
    await settle();
    expect(result.current.loading).toBe(false);
    expect(result.current.data?.date).toBe("2026-11-23");
    expect(result.current.error).toBeNull();
    expect(result.current.lastGoodAt?.toISOString()).toBe("2026-11-23T18:00:00.000Z");
  });

  it("refetches about every minute", async () => {
    renderHook(() => useToday());
    await settle();
    expect(calls).toHaveLength(1);
    await tick(59_000);
    expect(calls).toHaveLength(1);
    await tick(1_000);
    expect(calls).toHaveLength(2);
    await tick(60_000);
    expect(calls).toHaveLength(3);
  });

  it("keeps the last good data and reports the error when a refetch fails", async () => {
    answers = [day("2026-11-23", "first"), new TypeError("offline")];
    const { result } = renderHook(() => useToday());
    await settle();
    await tick(60_000);
    expect(result.current.error).toMatchObject({ kind: "network" });
    expect(result.current.data?.items[0]?.title).toBe("first");
    expect(result.current.lastGoodAt?.toISOString()).toBe("2026-11-23T18:00:00.000Z");
    expect(result.current.loading).toBe(false);
  });

  it("recovers on the next success and clears the error", async () => {
    answers = [day("2026-11-23", "first"), new TypeError("offline"), day("2026-11-23", "second")];
    const { result } = renderHook(() => useToday());
    await settle();
    await tick(60_000);
    expect(result.current.error).not.toBeNull();
    await tick(60_000);
    expect(result.current.error).toBeNull();
    expect(result.current.data?.items[0]?.title).toBe("second");
    expect(result.current.lastGoodAt?.toISOString()).toBe("2026-11-23T18:02:00.000Z");
  });

  it("reports an error and no data when the very first load fails", async () => {
    answers = [new TypeError("offline")];
    const { result } = renderHook(() => useToday());
    await settle();
    expect(result.current.data).toBeNull();
    expect(result.current.error).toMatchObject({ kind: "network" });
    expect(result.current.lastGoodAt).toBeNull();
    expect(result.current.loading).toBe(false);
  });

  it("stops polling and updates nothing after unmount", async () => {
    const { unmount } = renderHook(() => useToday());
    await settle();
    unmount();
    await tick(180_000);
    expect(calls).toHaveLength(1);
  });

  it("ignores an answer that arrives after unmount", async () => {
    let release: (r: Response) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((resolve) => (release = resolve))),
    );
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    const { unmount } = renderHook(() => useToday());
    unmount();
    await act(async () => {
      release(new Response(JSON.stringify(day("2026-11-23"))));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(errors).not.toHaveBeenCalled();
  });

  it("refetches when the tab becomes visible again", async () => {
    renderHook(() => useToday());
    await settle();
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(calls).toHaveLength(1);
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(calls).toHaveLength(2);
  });

  it("asks for another date and drops the old day's data while it loads", async () => {
    answers = [day("2026-11-23"), day("2026-11-24")];
    const { result, rerender } = renderHook(({ date }: { date?: string }) => useToday(date), {
      initialProps: { date: undefined as string | undefined },
    });
    await settle();
    rerender({ date: "2026-11-24" });
    expect(result.current.data).toBeNull();
    expect(result.current.loading).toBe(true);
    await settle();
    expect(calls).toEqual(["/today", "/today?date=2026-11-24"]);
    expect(result.current.data?.date).toBe("2026-11-24");
  });

  it("never shows the previous date's data when loading the new date fails", async () => {
    answers = [day("2026-11-23"), new TypeError("offline")];
    const { result, rerender } = renderHook(({ date }: { date?: string }) => useToday(date), {
      initialProps: { date: "2026-11-23" as string | undefined },
    });
    await settle();
    rerender({ date: "2026-11-24" });
    await settle();
    expect(result.current.data).toBeNull();
    expect(result.current.error).toMatchObject({ kind: "network" });
    expect(result.current.loading).toBe(false);
  });

  it("ignores a slow answer for a date that is no longer the one asked for", async () => {
    const pending: Array<(r: Response) => void> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise<Response>((resolve) => {
            pending.push(resolve);
          }),
      ),
    );
    const { result, rerender } = renderHook(({ date }: { date?: string }) => useToday(date), {
      initialProps: { date: "2026-11-23" as string | undefined },
    });
    rerender({ date: "2026-11-24" });
    await act(async () => {
      pending[1]?.(new Response(JSON.stringify(day("2026-11-24"))));
      pending[0]?.(new Response(JSON.stringify(day("2026-11-23"))));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.data?.date).toBe("2026-11-24");
  });

  it("offers refetch to load right now", async () => {
    const { result } = renderHook(() => useToday());
    await settle();
    await act(async () => {
      result.current.refetch();
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(calls).toHaveLength(2);
  });
});
