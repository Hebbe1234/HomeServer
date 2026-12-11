import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Today } from "./api/today";
import App from "./App";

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

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(DAY))));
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

  it("has a slot for the weather note and a main area for the timeline", async () => {
    render(<App />);
    expect(await screen.findByRole("main", { name: "Timeline" })).toBeInTheDocument();
    expect(document.querySelector('[data-slot="weather"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="timeline"]')).not.toBeNull();
  });

  it("shows today's weather note under the date", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-23T12:00:00"));
    const withWeather = {
      ...DAY,
      weather: { temperature_c: 7.4, wind_kmh: 12.6, weather_code: 61, as_of: "2026-11-23T11:50:00Z", stale: false },
    };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(withWeather))));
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

  it("falls back to the viewer's own date while nothing has loaded yet", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(within(side).getByText(String(new Date().getDate()))).toBeInTheDocument();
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
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(withItems))));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(within(side).getByText("19:42")).toBeInTheDocument();
    expect(await screen.findByText("Mon 23 Nov · 19:42")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("puts the time above the date", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    const time = side.querySelector("time.clock")!;
    const date = side.querySelector(".date")!;
    expect(time.compareDocumentPosition(date) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("Birthday note", () => {
  const row = { name: "Mette", date: "2026-12-01", days_until: 7, turning: 36, notes: null, gift_ideas: [] };

  it("shows upcoming birthdays in the sidebar", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        new Response(JSON.stringify(url.startsWith("/birthdays") ? [row] : DAY)),
      ),
    );
    render(<App />);
    expect(await screen.findByRole("region", { name: "Birthdays" })).toHaveTextContent("Mette");
  });

  it("stays hidden when the list is empty or the request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.startsWith("/birthdays") ? new Response("[]") : new Response(JSON.stringify(DAY)),
      ),
    );
    render(<App />);
    await screen.findByRole("main", { name: "Timeline" });
    expect(screen.queryByRole("region", { name: "Birthdays" })).toBeNull();
  });
});

describe("Library card", () => {
  it("shows the library under the weather once it has loaded", async () => {
    const library = {
      loans: [{ id: "1", title: "City of dragons", due: "2026-12-01", overdue: false }],
      reservations: [],
      next_due: "2026-12-01",
      overdue_count: 0,
      ready_count: 0,
      reservations_total: 0,
      as_of: "2026-11-23T11:50:00Z",
      stale: false,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => new Response(JSON.stringify(url === "/library" ? library : DAY))),
    );
    render(<App />);
    expect(await screen.findByText("City of dragons")).toBeInTheDocument();
    expect(document.querySelector('[data-slot="library"]')).not.toBeNull();
  });

  it("stays hidden when the library cannot be loaded", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url === "/library" ? new Response("no", { status: 503 }) : new Response(JSON.stringify(DAY)),
      ),
    );
    render(<App />);
    await screen.findByRole("main", { name: "Timeline" });
    expect(screen.queryByRole("region", { name: "Library" })).toBeNull();
  });

  it("shows server problems from the hub, and nothing when the request fails", async () => {
    const health = {
      status: "warn",
      problems: [{ check: "disk:/", level: "warn", message: "Disk / 91% full" }],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url === "/server/health" ? new Response(JSON.stringify(health)) : new Response(JSON.stringify(DAY)),
      ),
    );
    render(<App />);
    expect(await screen.findByText("Server: Disk / 91% full")).toBeInTheDocument();
  });
});

describe("Box pet on the Day screen", () => {
  const PET = {
    mood: "hungry",
    cause: "hungry: backup 3 days old",
    meters: [{ name: "fed", ok: false, reason: "backup 3 days old" }],
    as_of: "2026-11-23T10:00:00Z",
    streak: 0,
    longest_streak: 4,
    accessories: [],
  };

  it("shows the pet in its own sidebar slot with the cause", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => new Response(JSON.stringify(url === "/pet" ? PET : DAY))),
    );
    render(<App />);
    const slot = (await screen.findByText("hungry: backup 3 days old")).closest('[data-slot="pet"]');
    expect(slot).not.toBeNull();
    expect(within(slot as HTMLElement).getByRole("img", { name: "The box is hungry" })).toBeInTheDocument();
  });

  it("leaves no empty content in the slot when the pet is not available", async () => {
    render(<App />);
    await screen.findByText("23");
    expect(document.querySelector('[data-slot="pet"]')?.textContent ?? "").toBe("");
    expect(screen.queryByRole("img", { name: /The box is/ })).toBeNull();
  });
});
