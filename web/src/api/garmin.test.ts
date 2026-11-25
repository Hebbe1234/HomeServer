import { describe, expect, it } from "vitest";

import { parseGarmin } from "./garmin";

const ACT = {
  activities: [
    { id: 1, name: "Ride", type: "virtual_ride", started_at: "2026-11-25T07:00:00Z", distance_m: 20000, duration_s: 3600, calories: null, avg_hr: null },
  ],
  as_of: "2026-11-25T08:00:00Z",
  stale: false,
};
const SLEEP = { days: [{ day: "2026-11-25", sleep_hours: 7.2 }], as_of: "2026-11-25T09:00:00Z", stale: false };

describe("parseGarmin", () => {
  it("accepts both answers and keeps the newest as_of", () => {
    const g = parseGarmin(ACT, SLEEP)!;
    expect(g?.activities).toHaveLength(1);
    expect(g.sleep[0]?.sleep_hours).toBe(7.2);
    expect(g?.as_of).toBe("2026-11-25T09:00:00Z");
    expect(g?.stale).toBe(false);
  });

  it("tolerates extra fields, null sleep and null as_of", () => {
    const g = parseGarmin({ ...ACT, as_of: null, extra: 1 }, { days: [{ day: "2026-11-25", sleep_hours: null }], as_of: null, stale: true });
    expect(g?.as_of).toBeNull();
    expect(g?.stale).toBe(true);
  });

  it("is stale when either answer is", () => {
    expect(parseGarmin({ ...ACT, stale: true }, SLEEP)?.stale).toBe(true);
  });

  it("rejects anything else", () => {
    expect(parseGarmin(null, SLEEP)).toBeNull();
    expect(parseGarmin({ activities: [{ type: 1 }] }, SLEEP)).toBeNull();
    expect(parseGarmin(ACT, { days: "x" })).toBeNull();
    expect(parseGarmin(ACT, { days: [{ day: 3, sleep_hours: 1 }] })).toBeNull();
  });
});
