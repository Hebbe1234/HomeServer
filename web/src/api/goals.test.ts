import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchGoals } from "./goals";

const goal = {
  id: 1,
  name: "Read",
  metric: "manual",
  unit: "books",
  period_start: "2026-01-01",
  period_end: "2026-12-31",
  target: 30,
  progress: 12,
  fraction: 0.4,
  expected_fraction: 0.5,
  projected_total: 24,
  days_left: 100,
  status: "behind",
  stale: false,
};

afterEach(() => vi.unstubAllGlobals());

describe("fetchGoals", () => {
  it("returns the goal list", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => [goal] }));
    expect(await fetchGoals()).toEqual([goal]);
  });

  it("rejects on HTTP errors and malformed bodies", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 503 }));
    await expect(fetchGoals()).rejects.toThrow(/503/);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => [{ ...goal, status: "x" }] }));
    await expect(fetchGoals()).rejects.toThrow(/goal list/);
  });
});
