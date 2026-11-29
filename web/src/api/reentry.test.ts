import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchReentry } from "./reentry";

afterEach(() => vi.unstubAllGlobals());

function stub(body: unknown, status = 200) {
  const mock = vi.fn<(url: string) => Promise<Response>>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("fetchReentry", () => {
  it("parses a none answer", async () => {
    const mock = stub({ state: "none", window: null, day_one: false, before: null, back: null });
    const r = await fetchReentry();
    expect(r.state).toBe("none");
    expect(mock.mock.calls[0]?.[0]).toBe("/reentry");
  });

  it("parses the back card and drops malformed entries", async () => {
    stub({
      state: "back",
      window: { start: "a", end: "b", source: "calendar", title: null },
      day_one: true,
      before: null,
      back: { lines: [{ kind: "task", title: "x", day: null, reason: "due_today" }, { nope: 1 }], hidden_overdue: 3, show_all: [] },
    });
    const r = await fetchReentry();
    expect(r.day_one).toBe(true);
    expect(r.back?.lines).toHaveLength(1);
    expect(r.back?.hidden_overdue).toBe(3);
  });

  it("rejects on HTTP errors and unknown shapes", async () => {
    stub({}, 500);
    await expect(fetchReentry()).rejects.toThrow(/HTTP 500/);
    stub({ hello: 1 });
    await expect(fetchReentry()).rejects.toThrow();
  });
});
