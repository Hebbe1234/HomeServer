import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchSearch, parseSnippet } from "./search";

const OK = { query: "mælk", total: 0, groups: [] };

afterEach(() => vi.unstubAllGlobals());

describe("fetchSearch", () => {
  it("asks /search with the encoded query", async () => {
    const f = vi.fn<(url: string) => Promise<Response>>(async () => new Response(JSON.stringify(OK)));
    vi.stubGlobal("fetch", f);
    await expect(fetchSearch("mælk & æg")).resolves.toEqual(OK);
    expect(f.mock.calls[0]?.[0]).toBe("/search?q=m%C3%A6lk%20%26%20%C3%A6g");
  });

  it("rejects on an HTTP error or a wrong shape", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 500 })));
    await expect(fetchSearch("ab")).rejects.toThrow(/500/);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));
    await expect(fetchSearch("ab")).rejects.toThrow();
  });
});

describe("parseSnippet", () => {
  it("splits marks from text and decodes entities", () => {
    expect(parseSnippet("Buy <mark>milk</mark> &amp; eggs")).toEqual([
      { text: "Buy ", mark: false },
      { text: "milk", mark: true },
      { text: " & eggs", mark: false },
    ]);
  });
  it("never produces markup from escaped tags", () => {
    expect(parseSnippet("&lt;script&gt;")).toEqual([{ text: "<script>", mark: false }]);
  });
});
