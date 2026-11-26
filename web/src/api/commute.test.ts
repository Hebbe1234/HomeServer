import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchCommute } from "./commute";

afterEach(() => vi.unstubAllGlobals());

const BODY = {
  directions: [
    {
      direction: "home_to_work",
      latest: { observed_at: "2026-11-24T06:00:00Z", travel_seconds: 900, delay_seconds: 0 },
      age_minutes: 3,
      live: true,
      verdict: "normal",
    },
  ],
  as_of: "2026-11-24T06:00:00Z",
  stale: false,
};

describe("fetchCommute", () => {
  it("returns a valid report", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(BODY))));
    expect((await fetchCommute()).directions[0]?.live).toBe(true);
  });

  it("rejects on 404 (no data yet)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
    await expect(fetchCommute()).rejects.toThrow("HTTP 404");
  });

  it("rejects an unexpected body", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ directions: [{}] }))));
    await expect(fetchCommute()).rejects.toThrow();
  });
});
