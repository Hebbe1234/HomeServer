import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchSourceBadges } from "./sourceBadges";

const GOOD = { id: "github", label: "GitHub", count: 2, stale: false, error: null, enabled: true };

afterEach(() => vi.unstubAllGlobals());

function answer(response: Response) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
}

describe("fetchSourceBadges", () => {
  it("returns the badges", async () => {
    answer(new Response(JSON.stringify([GOOD])));
    expect(await fetchSourceBadges()).toEqual([GOOD]);
  });

  it("rejects on an HTTP error", async () => {
    answer(new Response("no", { status: 500 }));
    await expect(fetchSourceBadges()).rejects.toThrow();
  });

  it("rejects on a body that is not a badge list", async () => {
    answer(new Response(JSON.stringify({ items: [] })));
    await expect(fetchSourceBadges()).rejects.toThrow();
  });
});
