import { afterEach, describe, expect, it, vi } from "vitest";

import { dismissBreaking, fetchBreaking } from "./news";

afterEach(() => vi.unstubAllGlobals());

const item = { id: "a1", title: "Bridge closed", link: "https://news.example/1", source: "Avis", published: "2026-12-17T11:53:00+00:00", minutes_ago: 7 };

describe("news api", () => {
  it("returns the items of GET /news/breaking", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ items: [item] }))));
    expect(await fetchBreaking()).toEqual([item]);
  });

  it("rejects an answer that is not a list of items", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ items: [{ nope: 1 }] }))));
    await expect(fetchBreaking()).rejects.toThrow();
  });

  it("rejects on HTTP errors", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    await expect(fetchBreaking()).rejects.toThrow(/500/);
  });

  it("posts the dismissal", async () => {
    const f = vi.fn(async () => new Response("{}"));
    vi.stubGlobal("fetch", f);
    await dismissBreaking("a1");
    expect(f).toHaveBeenCalledWith("/news/breaking/a1/dismiss", expect.objectContaining({ method: "POST" }));
  });
});
