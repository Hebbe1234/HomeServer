import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchBrief } from "./brief";

const BRIEF = { date: "2026-11-24", text: "Good morning\n2 events", as_of: "2026-11-24T06:00:00+01:00" };

afterEach(() => vi.unstubAllGlobals());

describe("fetchBrief", () => {
  it("returns the brief", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(BRIEF)));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchBrief()).resolves.toEqual(BRIEF);
    expect(fetchMock).toHaveBeenCalledWith("/brief", expect.anything());
  });

  it("rejects on an HTTP error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 500 })));
    await expect(fetchBrief()).rejects.toThrow("HTTP 500");
  });

  it("rejects on an answer that is not a brief", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ date: "x" }))));
    await expect(fetchBrief()).rejects.toThrow("not a brief");
  });
});
