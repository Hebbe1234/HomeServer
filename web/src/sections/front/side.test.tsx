import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, json, renderWith, settle, today } from "../testHub";
import { frontCatalog } from "./catalog";
import { body, meta, preload, show } from "./testFront";

preload();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 29, 12, 5, 0));
  window.localStorage.clear();
});
afterEach(() => {
  resetAnswered();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const WEATHER = { temperature_c: 7.4, wind_kmh: 12.6, weather_code: 61, as_of: "2026-12-29T11:00:00Z", stale: false };
const PRICES = {
  hours: [{ start: "2026-12-29T12:00:00+01:00", dkk_per_kwh: 1.234 }],
  current: { start: "2026-12-29T12:00:00+01:00", dkk_per_kwh: 1.234 },
  window_hours: 3,
  cheapest_window: null,
  as_of: "2026-12-29T10:55:00Z",
  stale: false,
};
const FUEL = {
  days: [{ day: "2026-12-29", dkk_per_liter: 13.37 }],
  current: { day: "2026-12-29", dkk_per_liter: 13.37 },
  label: "Benzin 95",
  as_of: "2026-12-29T06:00:00Z",
  stale: false,
};
const LIBRARY = {
  loans: [{ id: "1", title: "City of dragons", due: "2027-01-20", overdue: false }],
  reservations: [],
  next_due: "2027-01-20",
  overdue_count: 0,
  ready_count: 0,
  reservations_total: 0,
  as_of: "2026-12-29T09:50:00Z",
  stale: false,
};
const PARCEL = {
  id: 1, tracking_number: "RR1", carrier: null, label: "Shoes", status: "out_for_delivery", status_text: null,
  eta: null, last_event_at: null, delivered_at: null, archived: false, created_at: "2026-12-20T10:00:00Z",
};

describe.each(["mini", "medium", "full"] as const)("clock %s", (view) => {
  it("shows the time and the hub's date", async () => {
    fakeHub({ "/today": body(today("2026-12-28")) });
    await show("clock", view);
    expect(screen.getByText("12:05")).toHaveClass("clock");
    expect(document.querySelector(".when .date")?.textContent).toBe("Mon 28 December");
  });

  it("uses the viewer's date while the hub has not answered", async () => {
    fakeHub({ "/today": () => new Promise<Response>(() => {}) });
    await show("clock", view);
    expect(document.querySelector(".date")?.textContent).toBe("Tue 29 December");
  });
});

describe.each(["mini", "medium", "full"] as const)("weather %s", (view) => {
  it("shows the live weather, with a page link in full only", async () => {
    fakeHub({ "/weather/current": body(WEATHER) });
    await show("weather", view);
    expect(screen.getByText("7°")).toBeInTheDocument();
    expect(screen.getByText("Light rain")).toBeInTheDocument();
    const link = screen.queryByRole("link", { name: "Weather page" });
    if (view === "full") expect(link).toHaveAttribute("href", "#/s/weather");
    else expect(link).toBeNull();
  });

  it("falls back to today's weather", async () => {
    fakeHub({ "/today": body({ ...today(), weather: WEATHER }) });
    await show("weather", view);
    expect(screen.getByText("7°")).toBeInTheDocument();
  });

  it("is not relevant without live weather on a day that is not today", async () => {
    fakeHub({ "/today": body({ ...today("2026-12-28"), weather: null }) });
    await show("weather", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe.each(["mini", "medium", "full"] as const)("price %s", (view) => {
  it("shows petrol and electricity", async () => {
    fakeHub({ "/prices": body(PRICES), "/fuel": body(FUEL) });
    await show("price", view);
    expect(screen.getByText("123")).toBeInTheDocument();
    expect(screen.getByText("13.37")).toBeInTheDocument();
  });

  it("says no data without either", async () => {
    fakeHub();
    await show("price", view, true);
    expect(screen.getByText("No data yet")).toBeInTheDocument();
  });

  it("is not relevant when the price list has nothing to draw", async () => {
    fakeHub({ "/prices": body({ ...PRICES, current: null, cheapest_window: null }) });
    await show("price", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe.each(["mini", "medium", "full"] as const)("library %s", (view) => {
  it("shows the loans, with a page link in full only", async () => {
    fakeHub({ "/library": body(LIBRARY) });
    await show("library", view);
    expect(screen.getByText("City of dragons")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Library 1/ })).toHaveAttribute("href", "#/s/library");
    expect(screen.queryByRole("link", { name: "Library page" }) !== null).toBe(view === "full");
  });
});

describe.each(["mini", "medium", "full"] as const)("parcels %s", (view) => {
  it("shows what is on its way", async () => {
    fakeHub({ "/parcels": body([PARCEL]) });
    await show("parcels", view);
    expect(screen.getByText("Out for delivery today: Shoes")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Parcels page" }) !== null).toBe(view === "full");
  });

  it("is not relevant when everything has arrived", async () => {
    fakeHub({ "/parcels": body([{ ...PARCEL, status: "delivered" }]) });
    await show("parcels", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

const TRIP = {
  id: 1,
  name: "Lisbon",
  destination: "Lisbon",
  start_date: "2027-01-21",
  end_date: "2027-01-23",
  note: null,
  days_until: 23,
  status: "upcoming",
  packed: 7,
  pack_total: 18,
};

describe.each(["mini", "medium", "full"] as const)("trip %s", (view) => {
  it("shows the countdown and packing progress within 60 days", async () => {
    fakeHub({ "/trips": body([TRIP]) });
    await show("trip", view);
    expect(screen.getByText("in 23 days")).toBeInTheDocument();
    expect(screen.getByText("7 of 18 packed")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Lisbon/ })).toHaveAttribute("href", "#/s/trips");
    expect(screen.queryByRole("link", { name: "Trips page" }) !== null).toBe(view === "full");
  });

  it("is not relevant when the next trip is more than 60 days away", async () => {
    fakeHub({ "/trips": body([{ ...TRIP, days_until: 61 }]) });
    await show("trip", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("says no data when the hub does not answer", async () => {
    fakeHub();
    await show("trip", view, true);
    expect(screen.getByText("No data yet")).toBeInTheDocument();
  });
});

describe.each(["mini", "medium", "full"] as const)("checkin %s", (view) => {
  it("asks how today was and saves the answer", async () => {
    const saved = { date: "2026-12-29", mood: 4, energy: 3, note: null };
    fakeHub({ "/checkins": body({ entries: [], today: null }), "POST /checkin": () => json(saved) });
    await show("checkin", view);
    const card = screen.getByRole("region", { name: "Check-in" });
    expect(within(card).getByText("How was today?")).toBeInTheDocument();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole("radio", { name: "Mood 4" }));
    await user.click(screen.getByRole("radio", { name: "Energy 3" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await settle();
    expect(screen.getByText("Mood 4/5 · Energy 3/5")).toBeInTheDocument();
  });

  it("is not relevant when the hub's day is not today", async () => {
    fakeHub({ "/checkins": body({ entries: [], today: null }), "/today": body(today("2026-12-28")) });
    await show("checkin", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("two copies of checkin", () => {
  it("show the saved answer in both", async () => {
    const saved = { date: "2026-12-29", mood: 4, energy: 3, note: null };
    let answered: unknown = null;
    fakeHub({
      "/checkins": () => json({ entries: [], today: answered }),
      "POST /checkin": () => {
        answered = saved;
        return json(saved);
      },
    });
    await renderWith(
      frontCatalog,
      <PageData needsToday>
        <SectionHost meta={meta("checkin")} view="mini" always={false} />
        <SectionHost meta={meta("checkin")} view="medium" always={false} />
      </PageData>,
    );
    const first = within(screen.getAllByRole("region", { name: "Check-in" })[0]!);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(first.getByRole("radio", { name: "Mood 4" }));
    await user.click(first.getByRole("radio", { name: "Energy 3" }));
    await user.click(first.getByRole("button", { name: "Save" }));
    await settle();
    expect(screen.getAllByText("Mood 4/5 · Energy 3/5")).toHaveLength(2);
    expect(screen.queryByRole("radio")).toBeNull();
  });
});
