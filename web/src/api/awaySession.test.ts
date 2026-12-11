import { beforeEach, describe, expect, it } from "vitest";

import { AWAY_AFTER_MS, beginSession, resetSession, touch } from "./awaySession";

const HOUR = 3_600_000;
const T = Date.parse("2026-12-11T12:00:00Z");

function store(initial: Record<string, string> = {}) {
  const data = { ...initial };
  return {
    getItem: (k: string) => data[k] ?? null,
    setItem: (k: string, v: string) => void (data[k] = v),
    data,
  };
}

beforeEach(() => resetSession());

describe("away session", () => {
  it("is not away on a first visit, and has no since", () => {
    const s = store();
    expect(beginSession(T, s)).toEqual({ away: false, since: null });
    expect(s.data["night-shift-last-active"]).toBe(new Date(T).toISOString());
  });

  it("is not away when the screen was used a moment ago (a reload, a wall tablet)", () => {
    const s = store({ "night-shift-last-active": new Date(T - HOUR).toISOString() });
    expect(beginSession(T, s).away).toBe(false);
  });

  it("is away after a long gap, counting from when the screen was last used", () => {
    const last = new Date(T - AWAY_AFTER_MS - 1).toISOString();
    const s = store({ "night-shift-last-active": last });
    expect(beginSession(T, s)).toEqual({ away: true, since: last });
  });

  it("decides once per page load, so heartbeats do not end the away state", () => {
    const last = new Date(T - 10 * HOUR).toISOString();
    const s = store({ "night-shift-last-active": last });
    expect(beginSession(T, s).away).toBe(true);
    touch(T + 1000, s);
    expect(beginSession(T + 2000, s)).toEqual({ away: true, since: last });
  });

  it("copes with garbage in storage", () => {
    expect(beginSession(T, store({ "night-shift-last-active": "nope" })).away).toBe(false);
  });
});
