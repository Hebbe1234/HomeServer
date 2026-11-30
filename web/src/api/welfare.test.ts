import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchWelfare, sayImFine } from "./welfare";

const BODY = { enabled: true, state: "nudge", hours_since_last_sign: 40.5 };

afterEach(() => vi.unstubAllGlobals());

describe("welfare api", () => {
  it("fetches the status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(BODY))),
    );
    await expect(fetchWelfare()).resolves.toEqual(BODY);
  });

  it("posts I'm fine", async () => {
    const f = vi.fn(
      async () => new Response(JSON.stringify({ ...BODY, state: "ok" })),
    );
    vi.stubGlobal("fetch", f);
    await expect(sayImFine()).resolves.toMatchObject({ state: "ok" });
    expect(f).toHaveBeenCalledWith(
      "/welfare/ok",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("rejects on HTTP errors and wrong shapes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("no", { status: 503 })),
    );
    await expect(fetchWelfare()).rejects.toThrow(/503/);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ state: "x" }))),
    );
    await expect(fetchWelfare()).rejects.toThrow();
  });
});
