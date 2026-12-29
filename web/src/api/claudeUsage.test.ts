import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchClaudeUsage, isClaudeUsage, useClaudeUsage, UsageNotEnabled, type Granularity } from "./claudeUsage";

const totals = {
  input_tokens: 1,
  output_tokens: 2,
  cache_read_tokens: 3,
  cache_write_tokens: 4,
  total_tokens: 10,
  estimated_cost_usd: 0.5,
  cost_estimated: true,
};
const headline = {
  period_start: "2026-11-25T10:00:00+01:00",
  tokens: 10,
  estimated_cost_usd: 0.5,
  previous_tokens: 5,
  previous_estimated_cost_usd: 0.25,
  change_tokens_pct: 100,
  change_cost_pct: null,
};
export const sample = {
  granularity: "day",
  start: "2026-11-24T00:00:00+01:00",
  end: "2026-11-26T00:00:00+01:00",
  buckets: [{ ...totals, start: "2026-11-25T00:00:00+01:00", end: "2026-11-26T00:00:00+01:00" }],
  totals,
  by_model: [{ ...totals, key: "opus" }],
  by_project: [{ ...totals, key: "HomeServer" }],
  by_token_kind: [{ kind: "input", tokens: 1, estimated_cost_usd: 0.1 }],
  headlines: { this_hour: headline, this_week: headline, this_month: headline },
};

afterEach(() => vi.unstubAllGlobals());

describe("isClaudeUsage", () => {
  it("accepts the hub's shape and tolerates extra fields", () => {
    expect(isClaudeUsage(sample)).toBe(true);
    expect(isClaudeUsage({ ...sample, extra: 1 })).toBe(true);
  });
  it("rejects missing or mistyped parts", () => {
    expect(isClaudeUsage(null)).toBe(false);
    expect(isClaudeUsage({ ...sample, buckets: [{ start: "x" }] })).toBe(false);
    expect(isClaudeUsage({ ...sample, headlines: undefined })).toBe(false);
  });
});

describe("fetchClaudeUsage", () => {
  it("sends granularity and window", async () => {
    const fn = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => sample });
    vi.stubGlobal("fetch", fn);
    await fetchClaudeUsage({ granularity: "week", from: "a", to: "b" });
    expect(fn.mock.calls[0]?.[0]).toBe("/claude-usage?granularity=week&from=a&to=b");
  });
  it("maps 404 to not enabled", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 404 }));
    await expect(fetchClaudeUsage({ granularity: "auto" })).rejects.toBeInstanceOf(UsageNotEnabled);
  });
  it("rejects a wrong shape", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({}) }));
    await expect(fetchClaudeUsage({ granularity: "auto" })).rejects.toThrow();
  });
});

describe("useClaudeUsage", () => {
  it("keeps the seeded data when the first switch away from it fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 500 }));
    const seed = sample;
    const hook = renderHook((granularity: Granularity) => useClaudeUsage({ granularity }, seed), {
      initialProps: "auto" as Granularity,
    });
    hook.rerender("week");
    expect(hook.result.current.data).toBe(seed);
    await waitFor(() => expect(hook.result.current.failed).toBe(true));
    expect(hook.result.current.data).toBe(seed);
    cleanup();
  });
});
