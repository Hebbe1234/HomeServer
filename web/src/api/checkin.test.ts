import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchCheckins, saveCheckin } from "./checkin";

const ENTRY = { date: "2026-11-25", mood: 3, energy: 4, note: null };

afterEach(() => vi.unstubAllGlobals());

describe("fetchCheckins", () => {
  it("returns the entries and today's answer", async () => {
    const body = { entries: [ENTRY], today: ENTRY };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
    await expect(fetchCheckins()).resolves.toEqual(body);
  });

  it("accepts no answer for today", async () => {
    const body = { entries: [], today: null };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
    await expect(fetchCheckins()).resolves.toEqual(body);
  });

  it("rejects on an HTTP error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 503 })));
    await expect(fetchCheckins()).rejects.toThrow(/503/);
  });

  it("rejects an answer of the wrong shape", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ entries: 1 }))));
    await expect(fetchCheckins()).rejects.toThrow();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ entries: [], today: { mood: "x" } }))),
    );
    await expect(fetchCheckins()).rejects.toThrow();
  });
});

describe("saveCheckin", () => {
  it("posts the answer as JSON and returns the stored entry", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(ENTRY), { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(saveCheckin({ mood: 3, energy: 4 })).resolves.toEqual(ENTRY);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/checkin");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ mood: 3, energy: 4 });
  });

  it("rejects without echoing the note when the hub refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("secret note", { status: 422 })));
    const error = await saveCheckin({ mood: 3, energy: 4, note: "secret note" }).catch((e) => e);
    expect(error).toBeInstanceOf(Error);
    expect(String(error.message)).toMatch(/422/);
    expect(String(error.message)).not.toContain("secret");
  });
});
