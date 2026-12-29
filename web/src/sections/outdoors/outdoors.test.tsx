import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import type { View } from "../types";
import { fakeHub, json, settle } from "../testHub";
import { outdoorsCatalog } from "./catalog";

// Saturday 2026-12-07, 12:00 local.
const NOW = new Date(2026, 11, 7, 12, 0, 0);
const at = (day: number, h: number, m: number) => new Date(2026, 11, day, h, m).toISOString();

const BODY: Record<string, unknown> = {
  "/presence/fresh-air": {
    streak_days: 3,
    text: "3 days indoors; Today 13:00-14:00 is dry and mild, and your calendar is free",
    starts_at: null,
    ends_at: null,
  },
  "/light": {
    status: "slot",
    daylight_hours: 7,
    text: "Best light: 11:40-12:20, 35% cloud, 20 free minutes",
    starts_at: at(7, 11, 40),
    ends_at: at(7, 12, 20),
    cloud_pct: 35,
    free_minutes: 20,
  },
  "/calendar/bridge-days": { line: "Fri 18 Dec is a bridge day: take it off and get 4 days" },
  "/nature": { status: "ok", as_of: null, notable: null, top_species: [], note: "Rare nearby: Kingfisher, 2 logged 3 km away, you are free this evening" },
  "/novelty": {
    status: "ok",
    index: 1,
    line: null,
    low_weeks: 3,
    note: "Novelty has been low for 3 weeks. Novelty index 0.12 (1 is all new); stalest: 0 new films in the last 30 days",
    nudge: { title: "Winter film night", venue: "Cinemateket", start: at(12, 19, 0), url: null },
  },
  "/weather/unusual": [
    { day: "2026-12-07", direction: "cold", temp_c: -6, median_c: 2, phrase: "Coldest 7 December since 2010" },
  ],
  "/fjord": { status: "ok", level_cm: 90, unusual: true, line: "High water in the fjord: +12 cm at Alborg Ost" },
  "/meter": { status: "ok", weak_fit: false, forecast_month_dkk: 1230, line: "Electricity: month ends about 1,230 kr, 200 kr over last December" },
  "/sky-tonight": {
    kind: "stars",
    window_start: at(7, 22, 0),
    window_end: at(8, 1, 30),
    max_kp: null,
    cloud_pct: 5,
    moon_phase: "new",
    moon_illumination: 0,
    moon_set: at(8, 0, 10),
    free: true,
  },
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function hub(overrides: Record<string, unknown> = {}) {
  const handlers: Record<string, () => Response> = {};
  for (const [path, body] of Object.entries({ ...BODY, ...overrides })) {
    handlers[path] = () => json(body);
  }
  return fakeHub(handlers);
}

/** One section in one view, inside PageData, as the layout draws it. */
async function show(id: string, view: View, always = false) {
  const meta = outdoorsCatalog.find((m) => m.id === id);
  if (!meta) throw new Error(`no section ${id}`);
  const result = render(
    <PageData needsToday={false}>
      <SectionHost meta={meta} view={view} always={always} />
    </PageData>,
  );
  await settle();
  return result;
}

describe("outdoors catalog", () => {
  it("lists the nine sections in order, all public, all folding in the outdoors area", () => {
    expect(outdoorsCatalog.map((m) => m.id)).toEqual([
      "fresh-air",
      "light",
      "bridge-day",
      "nature",
      "novelty",
      "unusual",
      "fjord",
      "meter",
      "sky",
    ]);
    for (const meta of outdoorsCatalog) {
      expect(meta.private, meta.id).toBe(false);
      expect(meta.folds, meta.id).toBe(true);
      expect(meta.area, meta.id).toBe("outdoors");
    }
  });
});

describe("fresh-air", () => {
  it("mini shows the hub's sentence under a short title", async () => {
    hub();
    await show("fresh-air", "mini");
    const region = await screen.findByRole("region", { name: "Fresh air" });
    expect(within(region).getByRole("heading", { name: "Fresh air" })).toBeInTheDocument();
    expect(within(region).getByText("3 days indoors; Today 13:00-14:00 is dry and mild, and your calendar is free")).toBeInTheDocument();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("fresh-air", "medium");
    expect(await screen.findByText("3 days indoors; Today 13:00-14:00 is dry and mild, and your calendar is free")).toBeInTheDocument();
    unmount();
    await show("fresh-air", "full");
    expect(await screen.findByText("3 days indoors; Today 13:00-14:00 is dry and mild, and your calendar is free")).toBeInTheDocument();
  });

  it("is not relevant without a sentence", async () => {
    hub({ "/presence/fresh-air": { streak_days: 0, text: null, starts_at: null, ends_at: null } });
    await show("fresh-air", "mini");
    expect(screen.queryByRole("region", { name: "Fresh air" })).toBeNull();
  });
});

describe("light", () => {
  it("mini builds the window and the cloud from the structured fields", async () => {
    hub();
    await show("light", "mini");
    const region = await screen.findByRole("region", { name: "Best light" });
    expect(within(region).getByText("11:40-12:20")).toBeInTheDocument();
    expect(within(region).getByText("35% cloud, 20 free minutes")).toBeInTheDocument();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("light", "medium");
    expect(await screen.findByText("Best light: 11:40-12:20, 35% cloud, 20 free minutes")).toBeInTheDocument();
    unmount();
    await show("light", "full");
    expect(await screen.findByText("Best light: 11:40-12:20, 35% cloud, 20 free minutes")).toBeInTheDocument();
  });

  it("is not relevant without a free slot", async () => {
    hub({ "/light": { status: "no_slot", daylight_hours: 7, text: null, starts_at: null, ends_at: null, cloud_pct: null, free_minutes: null } });
    await show("light", "mini");
    expect(screen.queryByRole("region", { name: "Best light" })).toBeNull();
  });
});

describe("bridge-day", () => {
  it("mini shows the line under a short title", async () => {
    hub();
    await show("bridge-day", "mini");
    const region = await screen.findByRole("region", { name: "Time off" });
    expect(within(region).getByText("Fri 18 Dec is a bridge day: take it off and get 4 days")).toBeInTheDocument();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("bridge-day", "medium");
    expect(await screen.findByText("Fri 18 Dec is a bridge day: take it off and get 4 days")).toBeInTheDocument();
    unmount();
    await show("bridge-day", "full");
    expect(await screen.findByText("Fri 18 Dec is a bridge day: take it off and get 4 days")).toBeInTheDocument();
  });

  it("is not relevant without a line", async () => {
    hub({ "/calendar/bridge-days": { line: null } });
    await show("bridge-day", "mini");
    expect(screen.queryByRole("region", { name: "Time off" })).toBeNull();
  });
});

describe("nature", () => {
  it("mini shows the note under a short title", async () => {
    hub();
    await show("nature", "mini");
    const region = await screen.findByRole("region", { name: "Nature" });
    expect(within(region).getByRole("heading", { name: "Nature" })).toBeInTheDocument();
    expect(within(region).getByText("Rare nearby: Kingfisher, 2 logged 3 km away, you are free this evening")).toBeInTheDocument();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("nature", "medium");
    expect(await screen.findByText("Rare nearby: Kingfisher, 2 logged 3 km away, you are free this evening")).toBeInTheDocument();
    unmount();
    await show("nature", "full");
    expect(await screen.findByText("Rare nearby: Kingfisher, 2 logged 3 km away, you are free this evening")).toBeInTheDocument();
  });

  it("is not relevant when stale", async () => {
    hub({ "/nature": { status: "stale", as_of: null, notable: null, top_species: [], note: "Rare nearby: Kingfisher, 2 logged 3 km away, you are free this evening" } });
    await show("nature", "mini");
    expect(screen.queryByRole("region", { name: "Nature" })).toBeNull();
  });
});

describe("novelty", () => {
  it("mini counts the quiet weeks and names the nudge from the structured fields", async () => {
    hub();
    await show("novelty", "mini");
    const region = await screen.findByRole("region", { name: "Novelty" });
    expect(within(region).getByText("3 quiet weeks in a row")).toBeInTheDocument();
    expect(within(region).getByText("Try Winter film night at Cinemateket")).toBeInTheDocument();
  });

  it("medium and full show the card with its nudge", async () => {
    hub();
    const { unmount } = await show("novelty", "medium");
    expect(await screen.findByText("Novelty has been low for 3 weeks. Novelty index 0.12 (1 is all new); stalest: 0 new films in the last 30 days")).toBeInTheDocument();
    expect(screen.getByText(/Winter film night/)).toBeInTheDocument();
    unmount();
    await show("novelty", "full");
    expect(await screen.findByText("Novelty has been low for 3 weeks. Novelty index 0.12 (1 is all new); stalest: 0 new films in the last 30 days")).toBeInTheDocument();
  });

  it("is not relevant without a note", async () => {
    hub({ "/novelty": { status: "ok", index: 1, line: null, low_weeks: 1, note: null, nudge: null } });
    await show("novelty", "mini");
    expect(screen.queryByRole("region", { name: "Novelty" })).toBeNull();
  });
});

describe("unusual", () => {
  it("mini shows the phrase and the temperature against the norm", async () => {
    hub();
    await show("unusual", "mini");
    const region = await screen.findByRole("region", { name: "Unusual weather" });
    expect(within(region).getByText("Coldest 7 December since 2010")).toBeInTheDocument();
    expect(within(region).getByText("-6 °C, usually 2 °C")).toBeInTheDocument();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("unusual", "medium");
    expect(await screen.findByText("Coldest 7 December since 2010")).toBeInTheDocument();
    unmount();
    await show("unusual", "full");
    expect(await screen.findByText("Coldest 7 December since 2010")).toBeInTheDocument();
  });

  it("is not relevant when the hub has no entry for today", async () => {
    hub({ "/weather/unusual": [{ day: "2026-12-08", direction: "warm", temp_c: 9, median_c: 3, phrase: "Warmest 8 December" }] });
    await show("unusual", "mini", true);
    expect(await screen.findByText("Nothing right now")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Unusual weather" })).toBeNull();
  });
});

describe("fjord", () => {
  it("mini shows the line and the level", async () => {
    hub();
    await show("fjord", "mini");
    const region = await screen.findByRole("region", { name: "Water level" });
    expect(within(region).getByText("High water in the fjord: +12 cm at Alborg Ost")).toBeInTheDocument();
    expect(screen.queryByText(/Level 90 cm/)).toBeNull();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("fjord", "medium");
    expect(await screen.findByText("High water in the fjord: +12 cm at Alborg Ost")).toBeInTheDocument();
    unmount();
    await show("fjord", "full");
    expect(await screen.findByText("High water in the fjord: +12 cm at Alborg Ost")).toBeInTheDocument();
  });

  it("is not relevant when the level is usual", async () => {
    hub({ "/fjord": { status: "ok", level_cm: 40, unusual: false, line: null } });
    await show("fjord", "mini");
    expect(screen.queryByRole("region", { name: "Water level" })).toBeNull();
  });
});

describe("meter", () => {
  it("mini shows the line and the month's forecast", async () => {
    hub();
    await show("meter", "mini");
    const region = await screen.findByRole("region", { name: "Electricity" });
    expect(within(region).getByRole("heading", { name: "Electricity" })).toBeInTheDocument();
    expect(within(region).getByText("Month ends about 1,230 kr, 200 kr over last December")).toBeInTheDocument();
    expect(screen.queryByText(/Forecast/)).toBeNull();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("meter", "medium");
    expect(await screen.findByText("Electricity: month ends about 1,230 kr, 200 kr over last December")).toBeInTheDocument();
    unmount();
    await show("meter", "full");
    expect(await screen.findByText("Electricity: month ends about 1,230 kr, 200 kr over last December")).toBeInTheDocument();
  });

  it("is not relevant when the forecast is as usual", async () => {
    hub({ "/meter": { status: "ok", weak_fit: false, forecast_month_dkk: 700, line: null } });
    await show("meter", "mini");
    expect(screen.queryByRole("region", { name: "Electricity" })).toBeNull();
  });
});

describe("sky", () => {
  it("mini builds the window, the moon and the calendar from the structured fields", async () => {
    hub();
    await show("sky", "mini");
    const region = await screen.findByRole("region", { name: "Sky tonight" });
    expect(within(region).getByText("Clear stars 22:00-01:30")).toBeInTheDocument();
    expect(within(region).getByText("Moon sets 00:10")).toBeInTheDocument();
    expect(within(region).getByText("You are free")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Sky tonight" })).toBeInTheDocument();
  });

  it("medium and full show the card", async () => {
    hub();
    const { unmount } = await show("sky", "medium");
    expect(await screen.findByText(/Clear stars tonight 22:00-01:30/)).toBeInTheDocument();
    unmount();
    await show("sky", "full");
    expect(await screen.findByText(/Clear stars tonight 22:00-01:30/)).toBeInTheDocument();
  });

  it("is not relevant when the hub has nothing to show", async () => {
    hub({ "/sky-tonight": null });
    await show("sky", "mini");
    expect(screen.queryByRole("region", { name: "Sky tonight" })).toBeNull();
  });
});
