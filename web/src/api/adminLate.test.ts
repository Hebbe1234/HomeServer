import { afterEach, describe, expect, it, vi } from "vitest";

import { AdminError, fetchIdeas, setAdminToken } from "./admin";
import { saveLayout } from "./layout";
import { fetchTrips } from "./trips";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const refused = () => vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 401 })));

describe("a refused request", () => {
  it.each([
    ["admin", () => fetchIdeas()],
    ["layout", () => saveLayout(null, { pages: [], areas: {}, known: [] })],
  ])("%s says which token it used", async (_name, send) => {
    setAdminToken("old");
    refused();
    const error = await send().then(() => null, (e: unknown) => e);
    expect(error).toBeInstanceOf(AdminError);
    expect((error as AdminError).token).toBe("old");
  });
});

describe("fetchTrips", () => {
  it("gives up after 15 s", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]")));
    await fetchTrips();
    expect(timeout).toHaveBeenCalledWith(15_000);
  });
});
