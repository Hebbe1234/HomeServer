import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken, setTasteStruck } from "./admin";
import { fetchTaste } from "./taste";

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("taste client", () => {
  it("loads the ledger with struck rows included", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ themes: [], recent: [], refreshed_at: null })));
    vi.stubGlobal("fetch", f);
    await expect(fetchTaste()).resolves.toEqual({ themes: [], recent: [], refreshed_at: null });
    expect((f.mock.calls as unknown[][])[0]?.[0]).toBe("/taste?include_struck=true");
  });

  it("rejects on a failing hub or a wrong shape", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    await expect(fetchTaste()).rejects.toThrow();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));
    await expect(fetchTaste()).rejects.toThrow();
  });

  it("strikes and unstrikes with the admin token and accepts the empty 204 answer", async () => {
    setAdminToken("tok");
    const f = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", f);
    await setTasteStruck(7, true);
    await setTasteStruck(7, false);
    const calls = f.mock.calls as unknown[][];
    expect(calls[0]?.[0]).toBe("/admin/taste/7/strike");
    expect(calls[1]?.[0]).toBe("/admin/taste/7/unstrike");
    expect(((calls[0]?.[1] as RequestInit).headers as Record<string, string>)["X-Admin-Token"]).toBe("tok");
    expect((calls[0]?.[1] as RequestInit).method).toBe("POST");
  });
});
