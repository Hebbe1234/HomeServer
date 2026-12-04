import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fetchNightShift, readLastSeen, writeLastSeen } from "./nightShift";

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

function stub(body: unknown, status = 200) {
  const mock = vi.fn<(url: string) => Promise<Response>>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("fetchNightShift", () => {
  it("passes since and parses the groups", async () => {
    const mock = stub({
      since: "2026-11-29T00:00:00Z",
      until: "2026-11-30T00:00:00Z",
      shipped: [{ kind: "pr", number: 5, title: "Fix", at: "x", closes: [], page: "github" }, { nope: 1 }],
      new_records: [{ page: "films", kind: "showing", count: 2 }],
      recovered: [{ page: "weather", error: "e", failed_at: "a", recovered_at: "b" }],
      failing: [{ page: "gcal", error: "boom" }],
      field_warnings: [{ source: "garmin", field: "resting_hr", days: 3, baseline: 0.97, text: "garmin: resting_hr empty for 3 days, was 97% filled" }, { nope: 1 }],
    });
    const r = await fetchNightShift("2026-11-29T00:00:00Z");
    expect(mock.mock.calls[0]?.[0]).toBe("/night-shift?since=2026-11-29T00%3A00%3A00Z");
    expect(r.shipped).toHaveLength(1);
    expect(r.newRecords).toEqual([{ page: "films", kind: "showing", count: 2 }]);
    expect(r.fieldWarnings).toEqual(["garmin: resting_hr empty for 3 days, was 97% filled"]);
    expect(r.hiccups.map((h) => [h.page, h.recovered])).toEqual([["gcal", false], ["weather", true]]);
  });

  it("omits since on the first visit and treats missing groups as empty", async () => {
    const mock = stub({ since: "a", until: "b" });
    const r = await fetchNightShift(null);
    expect(mock.mock.calls[0]?.[0]).toBe("/night-shift");
    expect(r.shipped).toEqual([]);
    expect(r.newRecords).toEqual([]);
    expect(r.fieldWarnings).toEqual([]);
  });

  it("rejects on HTTP errors", async () => {
    stub({}, 500);
    await expect(fetchNightShift(null)).rejects.toThrow(/HTTP 500/);
  });
});

describe("last seen", () => {
  it("round-trips through storage", () => {
    expect(readLastSeen()).toBeNull();
    writeLastSeen("2026-11-30T10:00:00Z");
    expect(readLastSeen()).toBe("2026-11-30T10:00:00Z");
  });
});
