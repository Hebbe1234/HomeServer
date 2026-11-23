import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchToday, TodayError, type Today } from "./today";

const SAMPLE: Today = {
  date: "2026-11-23",
  in_window: true,
  items: [
    {
      kind: "event",
      id: "e1",
      title: "Padel",
      group: "timed",
      start: "2026-11-23T20:30:00+01:00",
      end: "2026-11-23T21:30:00+01:00",
      priority: null,
      state: "upcoming",
    },
  ],
  tomorrow_preview: [],
  weather: { temperature_c: 7.4, wind_kmh: 12.6, weather_code: 61, as_of: "2026-11-23T18:30:00Z", stale: false },
  sources: {
    weather: { available: true, as_of: "2026-11-23T18:30:00Z", stale: false },
    todoist: { available: true, as_of: "2026-11-23T18:30:00Z", stale: false },
    gcal: { available: false, as_of: null, stale: false },
  },
};

function stubFetch(impl: (url: string, init?: RequestInit) => Promise<Response>) {
  const fn = vi.fn(impl);
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("fetchToday", () => {
  it("returns the parsed day", async () => {
    stubFetch(async () => new Response(JSON.stringify(SAMPLE)));
    expect(await fetchToday()).toEqual(SAMPLE);
  });

  it("asks for /today without a date by default and with ?date= when given one", async () => {
    const fn = stubFetch(async () => new Response(JSON.stringify(SAMPLE)));
    await fetchToday();
    await fetchToday("2026-11-24");
    expect(fn.mock.calls.map((c) => c[0])).toEqual(["/today", "/today?date=2026-11-24"]);
  });

  it("passes the abort signal on", async () => {
    const fn = stubFetch(async () => new Response(JSON.stringify(SAMPLE)));
    const controller = new AbortController();
    await fetchToday(undefined, controller.signal);
    expect(fn.mock.calls[0]?.[1]?.signal).toBeDefined();
  });

  it("throws a network error when the request cannot be made", async () => {
    stubFetch(async () => Promise.reject(new TypeError("offline")));
    await expect(fetchToday()).rejects.toMatchObject({ kind: "network" });
  });

  it("throws an http error with the status for a non-2xx answer", async () => {
    stubFetch(async () => new Response("boom", { status: 503 }));
    const error = await fetchToday().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(TodayError);
    expect(error).toMatchObject({ kind: "http", status: 503 });
  });

  it("throws a parse error for a body that is not JSON or not a day", async () => {
    stubFetch(async () => new Response("<html>"));
    await expect(fetchToday()).rejects.toMatchObject({ kind: "parse" });
    stubFetch(async () => new Response(JSON.stringify({ items: "nope" })));
    await expect(fetchToday()).rejects.toMatchObject({ kind: "parse" });
  });

  it("does not leak the body of an error answer into the message", async () => {
    stubFetch(async () => new Response("secret internals", { status: 500 }));
    const error = (await fetchToday().catch((e: unknown) => e)) as TodayError;
    expect(error.message).not.toContain("secret");
  });

  it("gives up with a timeout error when the hub never answers", async () => {
    vi.useFakeTimers();
    stubFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
        }),
    );
    const result = fetchToday(undefined, undefined, 5000).catch((e: unknown) => e);
    await vi.advanceTimersByTimeAsync(5000);
    expect(await result).toMatchObject({ kind: "timeout" });
    vi.useRealTimers();
  });

  it("rethrows an abort from the caller as an abort, not as a hub failure", async () => {
    stubFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
        }),
    );
    const controller = new AbortController();
    const result = fetchToday(undefined, controller.signal).catch((e: unknown) => e);
    controller.abort();
    expect(await result).toMatchObject({ kind: "aborted" });
  });
});
