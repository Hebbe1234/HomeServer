import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchServerHealth } from "./serverHealth";

const OK = {
  status: "warn",
  problems: [{ check: "disk:/", level: "warn", message: "Disk / 91% full" }],
  metrics: null,
  as_of: null,
  stale: true,
};

afterEach(() => vi.unstubAllGlobals());

describe("fetchServerHealth", () => {
  it("returns the verdict", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(OK))));
    const health = await fetchServerHealth();
    expect(health.status).toBe("warn");
    expect(health.problems[0]?.message).toBe("Disk / 91% full");
  });

  it("rejects on an HTTP error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 503 })));
    await expect(fetchServerHealth()).rejects.toThrow(/503/);
  });

  it("rejects an answer that is not a verdict", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ date: "x" }))));
    await expect(fetchServerHealth()).rejects.toThrow();
  });
});
