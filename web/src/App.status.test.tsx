import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DayItem, Today } from "./api/today";
import App from "./App";

function item(id: string, title: string): DayItem {
  return { kind: "event", id, title, group: "timed", start: "2026-11-23T20:30:00+01:00", end: null, priority: null, state: "upcoming" };
}

const FRESH = { available: true, as_of: "2026-11-23T11:55:00Z", stale: false };

function day(extra: Partial<Today> = {}): Today {
  return {
    date: "2026-11-23",
    in_window: true,
    items: [],
    tomorrow_preview: [],
    weather: null,
    sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
    ...extra,
  };
}

let answers: Array<Today | Error>;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  vi.setSystemTime(new Date(2026, 10, 23, 12, 0));
  answers = [day()];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url.startsWith("/activities") || url.startsWith("/garmin")) return Promise.reject(new TypeError("no garmin in this test"));
      if (url === "/library") return Promise.reject(new TypeError("no library in this test"));
      if (url.startsWith("/birthdays")) return Promise.reject(new TypeError("no birthdays in this test"));
      if (url.startsWith("/prices")) return Promise.reject(new TypeError("no prices in this test"));
      if (url.startsWith("/weather")) return Promise.reject(new TypeError("no weather in this test"));
      if (url.startsWith("/fuel")) return Promise.reject(new TypeError("no fuel in this test"));
      if (url === "/commute") return Promise.reject(new TypeError("no commute in this test"));
      if (url === "/film-night") return Promise.reject(new TypeError("no film night in this test"));
      if (url === "/streaming/now") return Promise.reject(new TypeError("no streaming in this test"));
      if (url === "/arr") return Promise.reject(new TypeError("no arr in this test"));
      if (url.startsWith("/presence")) return Promise.reject(new TypeError("no presence in this test"));
      if (url === "/brief") return Promise.reject(new TypeError("no brief in this test"));
      if (url.startsWith("/tasks/graveyard")) return Promise.reject(new TypeError("no graveyard in this test"));
      if (url === "/tasks/triage") return Promise.reject(new TypeError("no triage in this test"));
      if (url.startsWith("/rhythms")) return Promise.reject(new TypeError("no rhythms in this test"));
      if (url.startsWith("/circle")) return Promise.reject(new TypeError("no circle in this test"));
      if (url === "/reentry") return Promise.reject(new TypeError("no reentry in this test"));
      if (url === "/ui-engagement") return Promise.reject(new TypeError("no engagement in this test"));
      if (url === "/horizon") return Promise.reject(new TypeError("no horizon in this test"));
      if (url === "/quest") return Promise.reject(new TypeError("no quest in this test"));
      if (url === "/worth-it/next") return Promise.reject(new TypeError("no worth it in this test"));
      if (url === "/cooling-off") return Promise.reject(new TypeError("no cooling-off in this test"));
      if (url === "/pocket") return Promise.reject(new TypeError("no pocket in this test"));
      if (url === "/shipped") return Promise.reject(new TypeError("no shipped in this test"));
      if (url.startsWith("/night-shift")) return Promise.reject(new TypeError("no night shift in this test"));
      if (url === "/calendar/bridge-days") return Promise.reject(new TypeError("no bridge days in this test"));
      if (url === "/novelty") return Promise.reject(new TypeError("no novelty in this test"));
      if (url === "/week-margin") return Promise.reject(new TypeError("no week margin in this test"));
      if (url === "/weather/unusual") return Promise.reject(new TypeError("no unusual in this test"));
      if (url === "/fjord") return Promise.reject(new TypeError("no fjord in this test"));
      if (url === "/meter") return Promise.reject(new TypeError("no meter in this test"));
      if (url === "/edition") return Promise.reject(new TypeError("no edition in this test"));
      if (url === "/nature") return Promise.reject(new TypeError("no nature in this test"));
      if (url === "/sun-patch") return Promise.reject(new TypeError("no sun patch in this test"));
      if (url === "/light") return Promise.reject(new TypeError("no light in this test"));
      if (url === "/sky-tonight") return Promise.reject(new TypeError("no sky in this test"));
      if (url === "/server/health") return Promise.reject(new TypeError("no health in this test"));
      if (url === "/pet") return Promise.reject(new TypeError("no pet in this test"));
      if (url.startsWith("/almanac")) return Promise.reject(new TypeError("no almanac in this test"));
      if (url === "/facts") return Promise.reject(new TypeError("no facts in this test"));
      if (url === "/shelf-trim") return Promise.reject(new TypeError("no shelf trim in this test"));
      if (url === "/sources/badges") return Promise.reject(new TypeError("no badges in this test"));
      if (url.startsWith("/checkins")) return Promise.reject(new TypeError("no check-ins in this test"));
      if (url === "/attention") return Promise.reject(new TypeError("no attention in this test"));
      if (url.startsWith("/welfare")) return Promise.reject(new TypeError("no welfare in this test"));
      const next = answers.length > 1 ? answers.shift()! : answers[0]!;
      return next instanceof Error ? Promise.reject(next) : Promise.resolve(new Response(JSON.stringify(next)));
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("Day screen states", () => {
  it("says Nothing planned for an empty day whose sources are fine", async () => {
    render(<App />);
    await advance(0);
    expect(screen.getByText("Nothing planned")).toBeInTheDocument();
  });

  it("shows the date and time line even on an empty day, above Nothing planned", async () => {
    render(<App />);
    await advance(0);
    expect(screen.getByText("Mon 23 Nov · 12:00")).toBeInTheDocument();
    expect(screen.getByText("Nothing planned")).toBeInTheDocument();
  });

  it("says there is no data for a day outside the window", async () => {
    answers = [day({ in_window: false })];
    render(<App />);
    await advance(0);
    expect(screen.getByText("No data for this day")).toBeInTheDocument();
    expect(screen.queryByText("Nothing planned")).toBeNull();
  });

  it("does not claim the day is empty while the calendar and tasks have no data at all", async () => {
    const none = { available: false, as_of: null, stale: false };
    answers = [day({ sources: { weather: FRESH, todoist: none, gcal: none } })];
    render(<App />);
    await advance(0);
    expect(screen.queryByText("Nothing planned")).toBeNull();
    expect(screen.getByText("Calendar: no data yet")).toBeInTheDocument();
    expect(screen.getByText("Tasks: no data yet")).toBeInTheDocument();
  });

  it("shows items, the tomorrow preview and a stale note without hiding anything", async () => {
    answers = [
      day({
        items: [item("a", "Padel")],
        tomorrow_preview: [item("b", "Dentist")],
        sources: { weather: FRESH, todoist: FRESH, gcal: { available: true, as_of: "2026-11-23T09:30:00Z", stale: true } },
      }),
    ];
    render(<App />);
    await advance(0);
    expect(screen.getByText("Padel")).toBeInTheDocument();
    expect(screen.getByText("Dentist")).toBeInTheDocument();
    expect(screen.getByText("Calendar: 2 h old")).toBeInTheDocument();
    expect(screen.queryByText("Nothing planned")).toBeNull();
  });

  it("attention request failing leaves the timeline visible", async () => {
    answers = [day({ items: [item("a", "Padel")] })];
    render(<App />);
    await advance(0);
    expect(screen.getByText("Padel")).toBeInTheDocument();
    expect(document.querySelector(".attention-line")).toBeNull();
  });

  it("shows the attention line under the brief when /attention answers", async () => {
    const base = globalThis.fetch as unknown as (url: string) => Promise<Response>;
    vi.stubGlobal("fetch", vi.fn((url: string) =>
      url === "/attention"
        ? Promise.resolve(new Response(JSON.stringify({ items: [{ id: "birthday", text: "Mia turns 7 tomorrow", topic: "me" }] })))
        : base(url),
    ));
    answers = [day({ items: [item("a", "Padel")] })];
    render(<App />);
    await advance(0);
    expect(screen.getByRole("link", { name: "Mia turns 7 tomorrow" })).toHaveAttribute("href", "#/t/me");
    expect(screen.getByText("Padel")).toBeInTheDocument();
  });

  it("shows only the banner when the very first load fails", async () => {
    answers = [new TypeError("offline")];
    render(<App />);
    await advance(0);
    expect(screen.getByRole("alert")).toHaveTextContent("Can't reach the hub");
    expect(screen.queryByText(/last updated/)).toBeNull();
    expect(screen.queryByText("Nothing planned")).toBeNull();
  });

  it("keeps the old data under the banner when a refetch fails, and clears it on recovery", async () => {
    answers = [day({ items: [item("a", "Padel")] }), new TypeError("offline"), day({ items: [item("a", "Padel")] })];
    render(<App />);
    await advance(0);
    expect(screen.queryByRole("alert")).toBeNull();

    await advance(60_000);
    expect(screen.getByRole("alert")).toHaveTextContent("Can't reach the hub");
    expect(screen.getByText(/last updated 12:00/)).toBeInTheDocument();
    expect(screen.getByText("Padel")).toBeInTheDocument();

    await advance(60_000);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Padel")).toBeInTheDocument();
  });
});
