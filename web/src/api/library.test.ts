import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchLibrary } from "./library";

const OK = {
  loans: [],
  reservations: [],
  next_due: null,
  overdue_count: 0,
  ready_count: 0,
  reservations_total: 0,
  as_of: "2026-11-24T10:00:00Z",
  stale: false,
};

afterEach(() => vi.unstubAllGlobals());

describe("fetchLibrary", () => {
  it("returns the status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(OK))));
    await expect(fetchLibrary()).resolves.toEqual(OK);
  });

  it("rejects on an HTTP error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 503 })));
    await expect(fetchLibrary()).rejects.toThrow(/503/);
  });

  it("rejects an answer that is not a library status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ date: "x" }))));
    await expect(fetchLibrary()).rejects.toThrow();
  });
});
