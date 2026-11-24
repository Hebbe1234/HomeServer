import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchBirthdays } from "./birthdays";

afterEach(() => vi.unstubAllGlobals());

const ROW = {
  name: "Mette",
  date: "2026-12-01",
  days_until: 7,
  turning: 36,
  notes: null,
  gift_ideas: [],
};

function stub(response: Response) {
  const fn = vi.fn<(url: string) => Promise<Response>>(async () => response);
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("fetchBirthdays", () => {
  it("asks for the next 14 days and returns the list", async () => {
    const fn = stub(new Response(JSON.stringify([ROW])));
    expect(await fetchBirthdays()).toEqual([ROW]);
    expect(fn.mock.calls[0]?.[0]).toBe("/birthdays?within=14");
  });

  it("rejects on HTTP errors and on a body that is not a list of birthdays", async () => {
    stub(new Response("no", { status: 503 }));
    await expect(fetchBirthdays()).rejects.toThrow();
    stub(new Response(JSON.stringify({ not: "a list" })));
    await expect(fetchBirthdays()).rejects.toThrow();
    stub(new Response(JSON.stringify([{ name: "x" }])));
    await expect(fetchBirthdays()).rejects.toThrow();
  });
});
