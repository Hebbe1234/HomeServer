import { beforeEach, describe, expect, it, vi } from "vitest";

import type { NightShift } from "./api/nightShift";
import { findNewSources } from "./newSources";
import { markSeen, readSeenAt } from "./sourceSeen";

const NOW = new Date("2026-11-30T12:00:00Z");

function answer(counts: Record<string, number>): NightShift {
  return {
    since: "",
    until: NOW.toISOString(),
    shipped: [],
    hiccups: [],
    fieldWarnings: [],
    newRecords: Object.entries(counts).map(([page, count]) => ({ page, kind: "record", count })),
  };
}

beforeEach(() => localStorage.clear());

describe("sourceSeen", () => {
  it("stores one time per source", () => {
    expect(readSeenAt("films")).toBeNull();
    markSeen("films", NOW);
    expect(readSeenAt("films")).toBe("2026-11-30T12:00:00.000Z");
    expect(readSeenAt("news")).toBeNull();
  });
});

describe("findNewSources", () => {
  it("flags sources with counts and not those without, using the last 24 h when never opened", async () => {
    const fetcher = vi.fn(async () => answer({ films: 2, news: 0 }));
    const r = await findNewSources(["films", "news", "weather"], NOW, undefined, fetcher, () => null);
    expect([...r]).toEqual(["films"]);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith("2026-11-29T12:00:00.000Z", undefined);
  });

  it("asks again with a source's own seenAt when it was opened after the baseline", async () => {
    const seen: Record<string, string | null> = { films: "2026-11-30T10:00:00.000Z", news: null };
    const fetcher = vi.fn(async (since: string | null) =>
      since === "2026-11-30T10:00:00.000Z" ? answer({}) : answer({ films: 3, news: 1 }),
    );
    const r = await findNewSources(["films", "news"], NOW, undefined, fetcher, (id) => seen[id] ?? null);
    expect([...r]).toEqual(["news"]);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("makes no request without sources", async () => {
    const fetcher = vi.fn();
    expect((await findNewSources([], NOW, undefined, fetcher)).size).toBe(0);
    expect(fetcher).not.toHaveBeenCalled();
  });
});
