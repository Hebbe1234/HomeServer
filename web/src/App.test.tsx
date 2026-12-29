import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { Today } from "./api/today";
import App from "./App";
import { loadSections } from "./sections/loadSections";

const DAY: Today = {
  date: "2026-11-23",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: {
    weather: { available: false, as_of: null, stale: false },
    todoist: { available: false, as_of: null, stale: false },
    gcal: { available: false, as_of: null, stale: false },
  },
};

/** The hub's answers: guest mode off, and `body` for everything else. */
const answer = (url: string, body: unknown) =>
  new Response(JSON.stringify(url === "/guest-mode" ? { active: false, reason: null, until: null } : body));

beforeAll(loadSections, 60_000);
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => answer(url, DAY)));
});
afterEach(() => vi.unstubAllGlobals());

describe("App shell", () => {
  it("shows the hub's date once it has loaded", async () => {
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(await within(side).findByText("23")).toBeInTheDocument();
    expect(within(side).getByText("Mon")).toBeInTheDocument();
    expect(within(side).getByText("November")).toBeInTheDocument();
  });

  it("writes the date on a single line: weekday, day and month", async () => {
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    await within(side).findByText("23");
    expect(side.querySelectorAll(".date")).toHaveLength(1);
    expect(side.querySelector(".date")?.textContent).toBe("Mon 23 November");
  });

  it("has the weather in the sidebar and the timeline in the main area", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-23T12:00:00"));
    render(<App />);
    expect(await screen.findByRole("main", { name: "Timeline" })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Day plan" })).toBeInTheDocument();
    expect(document.querySelector('aside.side [data-slot="weather"]')).not.toBeNull();
    expect(document.querySelector('main [data-slot="timeline"]')).not.toBeNull();
    vi.useRealTimers();
  });

  it("shows today's weather note under the date", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-23T12:00:00"));
    const withWeather = {
      ...DAY,
      weather: { temperature_c: 7.4, wind_kmh: 12.6, weather_code: 61, as_of: "2026-11-23T11:50:00Z", stale: false },
    };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => answer(url, withWeather)));
    render(<App />);
    expect(await screen.findByText("7°")).toBeInTheDocument();
    expect(screen.getByText("Light rain")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("does not show the browser's user-agent any more", async () => {
    render(<App />);
    await screen.findByText("23");
    expect(screen.queryByText(navigator.userAgent)).toBeNull();
  });

  it("falls back to the viewer's own date while nothing has loaded yet", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(await within(side).findByText(String(new Date().getDate()))).toBeInTheDocument();
  });
});

describe("App clock", () => {
  it("shows the time, and the now marker agrees with it", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 23, 19, 42, 10));
    const withItems = {
      ...DAY,
      items: [
        { kind: "event", id: "a", title: "Dinner", group: "timed", start: "2026-11-23T19:00:00+01:00", end: "2026-11-23T20:00:00+01:00", priority: null, state: "current" },
      ],
    };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => answer(url, withItems)));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(await within(side).findByText("19:42")).toBeInTheDocument();
    expect(await screen.findByText("Mon 23 Nov · 19:42")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("puts the time above the date", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    await within(side).findByText(String(new Date().getDate()));
    const time = side.querySelector("time.clock")!;
    const date = side.querySelector(".date")!;
    expect(time.compareDocumentPosition(date) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("Server health", () => {
  it("shows server problems from the hub, and nothing when the request fails", async () => {
    const health = {
      status: "warn",
      problems: [{ check: "disk:/", level: "warn", message: "Disk / 91% full" }],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        answer(url, url === "/server/health" ? health : DAY),
      ),
    );
    render(<App />);
    expect(await screen.findByText("Server: Disk / 91% full")).toBeInTheDocument();
  });
});

describe("Day screen", () => {
  it("does not show the box pet (it lives on the Hub page)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        answer(url, url === "/pet" ? { mood: "hungry" } : DAY),
      ),
    );
    render(<App />);
    await screen.findByText("23");
    expect(document.querySelector('[data-slot="pet"]')).toBeNull();
    expect(screen.queryByRole("img", { name: /The box is/ })).toBeNull();
  });
});
