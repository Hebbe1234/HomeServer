import { screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "commute")!;
const NOW = new Date(2026, 11, 29, 8, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const direction = (extra = {}) => ({
  direction: "home_to_work",
  latest: { observed_at: "2026-12-29T07:55:00", travel_seconds: 1500, delay_seconds: 0 },
  typical_now: 1200,
  delta_seconds: 480,
  age_minutes: 5,
  live: true,
  verdict: "much_slower",
  next_typical: null,
  cause: "roadworks",
  ...extra,
});
const hub = (directions: unknown[]) => ({
  "/commute": () => json({ directions, as_of: "2026-12-29T07:55:00", stale: false }),
});

describe("commute section", () => {
  it("mini says direction, minutes and the verdict", async () => {
    await show(meta, "mini", hub([direction()]));
    expect(screen.getByRole("heading", { name: "Commute" })).toBeInTheDocument();
    expect(lines()).toEqual(["To work 25 min", "+8 min · leave a bit earlier"]);
    expect(openLink()).not.toBeNull();
  });

  it("mini gives the age of an old value", async () => {
    await show(meta, "mini", hub([direction({ live: false, verdict: null })]));
    expect(lines()).toEqual(["To work 25 min", "5 min ago"]);
  });

  it.each(["medium", "full"] as const)("%s is the commute note", async (view) => {
    await show(meta, view, hub([direction()]));
    expect(screen.getByRole("region", { name: "Commute" })).toHaveTextContent(
      "To work 25 min+8 min · leave a bit earlierroadworks",
    );
  });

  it("is not relevant without directions", async () => {
    await show(meta, "full", hub([]));
    expect(document.querySelector('[data-slot="commute"]')).toBeNull();
    expect(meta.folds).toBe(true);
  });
});
