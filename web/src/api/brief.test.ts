import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchBrief } from "./brief";

const BRIEF = {
  date: "2026-11-24",
  text: "Good morning\n2 events",
  as_of: "2026-11-24T06:00:00+01:00",
};

afterEach(() => vi.unstubAllGlobals());

describe("fetchBrief", () => {
  it("returns the brief", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(BRIEF)));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchBrief()).resolves.toEqual(BRIEF);
    expect(fetchMock).toHaveBeenCalledWith("/brief", expect.anything());
  });

  it("keeps well-formed sections", async () => {
    const sections = {
      lead: "Hi.",
      weather: {
        temperature_c: 8,
        condition: "rain",
        wind_kmh: 3,
        high_c: 9,
        low_c: 4,
        hint: "umbrella",
      },
      schedule: [{ time: null, title: "Holiday", kind: "event" }],
      heads_up: ["Birthday: Anna today."],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ ...BRIEF, sections }))),
    );
    await expect(fetchBrief()).resolves.toEqual({ ...BRIEF, sections });
  });

  it("drops malformed sections but still returns the brief", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ ...BRIEF, sections: { lead: 3 } })),
      ),
    );
    await expect(fetchBrief()).resolves.toEqual(BRIEF);
  });

  it("keeps a hub audio path and ignores anything else", async () => {
    const audio_url = "/brief/audio/2026-11-24.mp3";
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ ...BRIEF, audio_url }))),
    );
    await expect(fetchBrief()).resolves.toEqual({ ...BRIEF, audio_url });
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              ...BRIEF,
              audio_url: "https://evil.example/a.mp3",
            }),
          ),
      ),
    );
    await expect(fetchBrief()).resolves.toEqual(BRIEF);
  });

  it("rejects on an HTTP error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("no", { status: 500 })),
    );
    await expect(fetchBrief()).rejects.toThrow("HTTP 500");
  });

  it("rejects on an answer that is not a brief", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ date: "x" }))),
    );
    await expect(fetchBrief()).rejects.toThrow("not a brief");
  });
});
