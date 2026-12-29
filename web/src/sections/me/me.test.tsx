import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { Preview } from "../../arrange/Preview";
import { LayoutProvider } from "../../hooks/useLayout";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, settle, today, type Handler } from "../testHub";
import type { View } from "../types";
import { resetAnswered } from "../answered";
import { meCatalog } from "./catalog";
import { shownTripwires } from "./TripwiresSection";

// Sunday 2026-12-13, 19:00 local: the week margin is due and the circle line shows.
const SUNDAY = new Date(2026, 11, 13, 19, 0, 0);
const MONDAY = new Date(2026, 11, 14, 19, 0, 0);

const VIEWS: View[] = ["mini", "medium", "full"];

const meta = (id: string) => {
  const found = meCatalog.find((m) => m.id === id);
  if (!found) throw new Error(`no section ${id}`);
  return found;
};

async function show(id: string, ...views: View[]) {
  const m = meta(id);
  const result = render(
    <LayoutProvider catalog={meCatalog}>
      <PageData needsToday={m.today === true}>
        {views.map((view, i) => (
          <div key={i} data-testid={`${view}-${i}`}>
            <SectionHost meta={m} view={view} always={false} />
          </div>
        ))}
      </PageData>
    </LayoutProvider>,
  );
  await settle();
  return result;
}

/** The "always" host line of a section that has nothing to say. */
async function quiet(id: string) {
  const m = meta(id);
  render(
    <LayoutProvider catalog={meCatalog}>
      <PageData needsToday={m.today === true}>
        <SectionHost meta={m} view="mini" always />
      </PageData>
    </LayoutProvider>,
  );
  await settle();
}

const lines = (root: HTMLElement) => [...root.querySelectorAll(".mini-line")].map((p) => p.textContent);

const answers = (body: unknown): Handler => () => json(body);

const fired = (id: number, text: string, value: number | null = null) => ({
  id,
  text,
  fired_at: "2026-12-13T08:00:00Z",
  fired_value: value,
});

// Load the lazy views first: on a busy host the first load can outlast settle().
beforeAll(() => Promise.all(meCatalog.map((m) => m.load())));
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(SUNDAY);
  localStorage.clear();
  shownTripwires.clear();
  resetAnswered();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("catalog", () => {
  it("lists the me sections in today's order", () => {
    expect(meCatalog.map((m) => [m.id, m.private, m.folds === true, m.today === true])).toEqual([
      ["tripwires", true, false, true],
      ["week-margin", false, true, false],
      ["garmin", true, true, false],
      ["welfare", true, false, false],
      ["wish", true, false, false],
      ["birthday", true, true, false],
      ["horizon", false, true, false],
      ["worth-it", true, false, false],
      ["rhythms", true, true, false],
      ["circle", true, true, false],
    ]);
    expect(meCatalog.every((m) => m.area === "me")).toBe(true);
  });
});

describe("tripwires", () => {
  const hub = (list: unknown[]) =>
    fakeHub({
      "/today": () => json({ ...today("2026-12-13"), tripwires: list }),
      "POST /tripwires/5/shown": () => json({}),
      "POST /tripwires/6/shown": () => json({}),
      "POST /tripwires/7/shown": () => json({}),
    });

  it("shows mini, medium and full, and reports a firing once", async () => {
    const fn = hub([fired(5, "Petrol dropped under 12 kr", 11.9), fired(6, "Rain"), fired(7, "Frost")]);
    await show("tripwires", ...VIEWS);
    const mini = screen.getByTestId("mini-0");
    expect(lines(mini)).toEqual(["Petrol dropped under 12 kr (11.9)", "Rain", "+1 more"]);
    for (const id of ["medium-1", "full-2"]) {
      const view = within(screen.getByTestId(id));
      expect(view.getByRole("region", { name: "You asked me to watch" })).toHaveTextContent(
        "Petrol dropped under 12 kr (11.9)RainFrost",
      );
    }
    for (const n of [5, 6, 7]) expect(calls(fn, `/tripwires/${n}/shown`), String(n)).toBe(1);
  });

  it("stays on screen after the hub stops sending it, also in a copy mounted later", async () => {
    hub([fired(5, "Petrol dropped under 12 kr")]);
    const first = await show("tripwires", "mini");
    const fn = hub([]);
    document.dispatchEvent(new Event("visibilitychange"));
    await settle();
    expect(screen.getByText("Petrol dropped under 12 kr")).toBeInTheDocument();
    first.unmount();
    await show("tripwires", "full");
    expect(screen.getByText("Petrol dropped under 12 kr")).toBeInTheDocument();
    expect(calls(fn, "/tripwires/5/shown")).toBe(0);
  });

  it("is not reported as shown by a preview, which leaves the reporting to the real section", async () => {
    const fn = hub([fired(5, "Petrol dropped under 12 kr")]);
    const preview = render(
      <LayoutProvider catalog={meCatalog}>
        <Preview meta={meta("tripwires")} />
      </LayoutProvider>,
    );
    await settle();
    expect(screen.getAllByText(/Petrol dropped under 12 kr/)).toHaveLength(3);
    expect(calls(fn, "/tripwires/5/shown")).toBe(0);
    preview.unmount();
    await show("tripwires", "mini");
    expect(calls(fn, "/tripwires/5/shown")).toBe(1);
  });

  it("is quiet without firings", async () => {
    hub([]);
    await quiet("tripwires");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("week-margin", () => {
  const margin = {
    days: [{ day: "2026-12-14", free_minutes: 300, busy_minutes: 200 }],
    total_minutes: 1800,
    baseline_minutes: 2400,
    history_weeks: 8,
    squeezed: true,
    overloaded_day: "2026-12-14",
    blockers: [{ title: "Workshop", minutes: 180, day: "2026-12-14" }],
    candidates: [
      { kind: "task", title: "Clean shed", reason: "low", day: null },
      { kind: "event", title: "Coffee", reason: "movable", day: "2026-12-15" },
    ],
  };

  it("shows mini, medium and full", async () => {
    fakeHub({ "/week-margin": answers(margin) });
    await show("week-margin", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual([
      "Tight: 30 h free, normal 40 h",
      "Could move: Clean shed +1 more",
      "Eating it: Workshop",
    ]);
    for (const id of ["medium-1", "full-2"]) {
      expect(within(screen.getByTestId(id)).getByRole("region", { name: "Week ahead" })).toHaveTextContent(
        "Tight week: 30 h free, a normal week has 40 h",
      );
    }
  });

  it("says just the total in a calm week", async () => {
    fakeHub({ "/week-margin": answers({ ...margin, squeezed: false }) });
    await show("week-margin", "mini");
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["30 h free, normal 40 h"]);
  });

  it("is not relevant outside Sunday evening and Thursday, or without a verdict", async () => {
    vi.setSystemTime(MONDAY);
    fakeHub({ "/week-margin": answers(margin) });
    await quiet("week-margin");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("is not relevant without a verdict", async () => {
    fakeHub({ "/week-margin": answers({ ...margin, squeezed: null }) });
    await quiet("week-margin");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("garmin", () => {
  const hub = (stale = false, asOf: string | null = "2026-12-13T09:00:00Z") =>
    fakeHub({
      "/activities": answers({
        activities: asOf
          ? [
              { id: 2, type: "virtual_ride", name: "Ride", started_at: "2026-12-12T17:00:00", distance_m: 20000, duration_s: 3600 },
              { id: 1, type: "running", name: "Morning run", started_at: "2026-12-13T08:00:00", distance_m: 5000, duration_s: 1800 },
            ]
          : [],
        as_of: asOf,
        stale,
      }),
      "/garmin/sleep": answers({ days: asOf ? [{ day: "2026-12-13", sleep_hours: 7.5 }] : [], as_of: asOf, stale }),
    });

  it("shows mini, medium and full", async () => {
    hub();
    await show("garmin", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Running 5.0 km · 0:30, today", "Sleep 7.5 h"]);
    for (const id of ["medium-1", "full-2"]) {
      const card = within(screen.getByTestId(id)).getByRole("region", { name: "Garmin" });
      expect(card).toHaveTextContent("Yesterday Virtual ride 20.0 km · 1:00");
      expect(card).toHaveTextContent("Sleep 7.5 h");
    }
  });

  it("says when the data is old", async () => {
    hub(true);
    await show("garmin", "mini");
    expect(lines(screen.getByTestId("mini-0"))).toContain("No fresh data");
  });

  it("is not relevant when Garmin has never delivered", async () => {
    hub(false, null);
    await quiet("garmin");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("welfare", () => {
  const nudge = { enabled: true, state: "nudge", hours_since_last_sign: 30 };
  const hub = () =>
    fakeHub({
      "/welfare/status": answers(nudge),
      "POST /welfare/ok": answers({ ...nudge, state: "ok" }),
    });

  it("shows mini, medium and full, each with the button", async () => {
    hub();
    await show("welfare", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Are you OK?"]);
    for (const id of ["mini-0", "medium-1", "full-2"]) {
      expect(within(screen.getByTestId(id)).getByRole("button", { name: "I'm fine" })).toBeInTheDocument();
    }
  });

  it.each(VIEWS)("leaves nothing behind in %s after the tap", async (view) => {
    const fn = hub();
    const { container } = await show("welfare", view);
    fireEvent.click(screen.getByRole("button", { name: "I'm fine" }));
    await settle();
    expect(calls(fn, "/welfare/ok")).toBe(1);
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("keeps the button and says so when the hub cannot be reached", async () => {
    fakeHub({ "/welfare/status": answers(nudge) });
    await show("welfare", "mini");
    fireEvent.click(screen.getByRole("button", { name: "I'm fine" }));
    await settle();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach the hub. Try again.");
    expect(screen.getByRole("button", { name: "I'm fine" })).toBeEnabled();
  });

  it.each([{ ...nudge, state: "ok" }, { ...nudge, enabled: false }, { ...nudge, state: "alert" }])(
    "is not relevant for %o",
    async (status) => {
      fakeHub({ "/welfare/status": answers(status) });
      await quiet("welfare");
      expect(screen.getByText("Nothing right now")).toBeInTheDocument();
    },
  );
});

describe("wish", () => {
  const wish = (id: number, name: string, price: number, due = true) => ({
    id,
    name,
    price,
    link: null,
    decide_on: "2026-12-13",
    due,
    outcome: null,
    card: {
      budget: { available: false, category: { available: false }, left_to_spend: { available: false } },
      duplicates: [],
      lines: [`Line for ${name}`],
    },
  });
  const drawer = (open: unknown[]) => ({ cooling_off_days: 14, saved_total: 0, open, decided: [] });
  const two = [wish(1, "Headphones", 1299), wish(2, "Lamp", 300), wish(3, "Later", 10, false)];

  it("shows mini, medium and full", async () => {
    fakeHub({ "/cooling-off": answers(drawer(two)) });
    await show("wish", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual([
      expect.stringMatching(/^Headphones, 1.299/),
      expect.stringMatching(/^Lamp, 300/),
    ]);
    const medium = within(screen.getByTestId("medium-1"));
    expect(medium.getByRole("article", { name: "Still want Headphones?" })).toHaveTextContent("Line for Headphones");
    expect(medium.queryByRole("article", { name: "Still want Lamp?" })).toBeNull();
    expect(medium.getByRole("link", { name: "+1 more to decide" })).toHaveAttribute("href", "#/x/wish");
    const full = within(screen.getByTestId("full-2"));
    expect(full.getAllByRole("article")).toHaveLength(2);
    expect(full.queryByText(/Later/)).toBeNull();
  });

  it("leaves nothing behind after the last answer, and reloads the drawer", async () => {
    let open: unknown[] = [wish(1, "Headphones", 1299)];
    const fn = fakeHub({
      "/cooling-off": () => json(drawer(open)),
      "POST /cooling-off/1/answer": () => {
        open = [];
        return json(wish(1, "Headphones", 1299));
      },
    });
    const { container } = await show("wish", "medium");
    const before = calls(fn, "/cooling-off");
    fireEvent.click(screen.getByRole("button", { name: "Drop" }));
    await settle();
    expect(container.querySelector(".slot")).toBeNull();
    expect(calls(fn, "/cooling-off")).toBeGreaterThan(before);
  });

  it("is not relevant when nothing is due", async () => {
    fakeHub({ "/cooling-off": answers(drawer([wish(3, "Later", 10, false)])) });
    await quiet("wish");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("birthday", () => {
  const person = (name: string, days: number, turning: number | null = null) => ({
    name,
    date: "2026-12-20",
    days_until: days,
    turning,
    notes: null,
    gift_ideas: [],
  });
  const many = [
    person("Mette", 1, 36),
    person("Bo", 7),
    person("Ane", 8),
    person("Carl", 9),
    person("Dan", 10),
    person("Eva", 11),
  ];

  it("shows mini, medium and full", async () => {
    fakeHub({ "/birthdays": answers(many) });
    await show("birthday", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Mette tomorrow, turns 36", "Bo in 7 days", "+4 more"]);
    const medium = within(screen.getByTestId("medium-1"));
    expect(medium.getByRole("link", { name: "Dan" })).toBeInTheDocument();
    expect(medium.queryByRole("link", { name: "Eva" })).toBeNull();
    expect(medium.getByRole("link", { name: "+1 more birthdays" })).toHaveAttribute("href", "#/x/birthday");
    expect(within(screen.getByTestId("full-2")).getByRole("link", { name: "Eva" })).toBeInTheDocument();
  });

  it("is not relevant without birthdays", async () => {
    fakeHub({ "/birthdays": answers([]) });
    await quiet("birthday");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("horizon", () => {
  const next = {
    next: { title: "Concert", date: "2026-12-30", days_until: 17, source: "calendar" },
    empty: false,
    empty_days: 0,
    calendar_stale: false,
    picks: [],
  };
  const empty = {
    next: null,
    empty: true,
    empty_days: 14,
    calendar_stale: false,
    picks: [{ id: "a", title: "Jazz night", venue: "Huset", starts_at: "", ics_url: "/horizon/a.ics" }],
  };

  it("shows the next thing in mini, medium and full", async () => {
    fakeHub({ "/horizon": answers(next) });
    await show("horizon", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Concert", "Wed 30 Dec, 17 days"]);
    for (const id of ["medium-1", "full-2"]) {
      expect(screen.getByTestId(id)).toHaveTextContent("Next to look forward to: Wed 30 Dec, Concert (17 days)");
    }
  });

  it("shows an empty horizon", async () => {
    fakeHub({ "/horizon": answers(empty) });
    await show("horizon", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Nothing planned for 14 days", "Idea: Jazz night"]);
    for (const id of ["medium-1", "full-2"]) {
      const view = within(screen.getByTestId(id));
      expect(view.getByRole("link", { name: "Add to calendar" })).toBeInTheDocument();
      expect(view.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    }
  });

  it("leaves no frame once dismissed, in any copy, also after a reload", async () => {
    fakeHub({ "/horizon": answers(empty) });
    const first = await show("horizon", "full");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await settle();
    expect(first.container.querySelector(".slot")).toBeNull();
    first.unmount();
    const again = await show("horizon", "mini");
    expect(again.container.querySelector(".slot")).toBeNull();
  });

  it.each([
    { ...next, calendar_stale: true },
    { ...next, next: null },
  ])("is not relevant for %o", async (body) => {
    fakeHub({ "/horizon": answers(body) });
    await quiet("horizon");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("worth-it", () => {
  const card = { transaction_id: "tx1", date: "2026-12-01", amount: 450, category: "Dining", days_ago: 12 };

  it("shows mini, medium and full", async () => {
    fakeHub({ "/worth-it/next": answers({ card }) });
    await show("worth-it", ...VIEWS);
    const mini = within(screen.getByTestId("mini-0"));
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["450 kr, Dining", "1 Dec"]);
    expect(mini.getByRole("link", { name: "Worth it? Answer" })).toHaveAttribute("href", "#/x/worth-it");
    for (const id of ["medium-1", "full-2"]) {
      const view = within(screen.getByTestId(id));
      expect(view.getByRole("region", { name: "Worth it?" })).toHaveTextContent("12 days ago: 450 kr, Dining (1 Dec)");
      expect(view.getByRole("button", { name: "Meh" })).toBeInTheDocument();
    }
  });

  it("is not relevant when nothing is due", async () => {
    fakeHub({ "/worth-it/next": answers({ card: null }) });
    await quiet("worth-it");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("rhythms", () => {
  const rhythm = (key: string, title: string) => ({
    title,
    typical_days: 7,
    last_seen: "2026-11-22",
    overdue_ratio: 3,
    key,
  });

  it("shows mini, medium and full", async () => {
    fakeHub({ "/rhythms/overdue": answers({ rhythms: [rhythm("a", "Call mum"), rhythm("b", "Haircut")] }) });
    await show("rhythms", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Call mum", "last 3 weeks ago, usually every 7 days", "+1 more"]);
    for (const id of ["medium-1", "full-2"]) {
      const view = within(screen.getByTestId(id));
      expect(view.getByText("Call mum: usually every 7 days, last 3 weeks ago")).toBeInTheDocument();
      expect(view.getByRole("button", { name: "Mute" })).toBeInTheDocument();
    }
  });

  it("is not relevant with no overdue rhythm", async () => {
    fakeHub({ "/rhythms/overdue": answers({ rhythms: [] }) });
    await quiet("rhythms");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("circle", () => {
  // As circle_line() in circle.py writes it.
  const line = "Mette: 9 weeks, you usually meet every 5. You are free Thursday evening and Saturday lunch";

  it("shows mini, medium and full on a Sunday", async () => {
    fakeHub({ "/circle": answers({ people: [{ line }] }) });
    await show("circle", ...VIEWS);
    expect(lines(screen.getByTestId("mini-0"))).toEqual([
      "Mette: 9 weeks ago",
      "usually every 5 weeks",
      "Free Thursday evening and Saturday lunch",
    ]);
    for (const id of ["medium-1", "full-2"]) expect(within(screen.getByTestId(id)).getByText(line)).toBeInTheDocument();
  });

  it("counts a single week as one, with or without free slots", async () => {
    fakeHub({ "/circle": answers({ people: [{ line: "Bo: 1 weeks, you usually meet every 1" }] }) });
    await show("circle", "mini");
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Bo: 1 week ago", "usually every 1 week"]);
  });

  it("keeps a line it cannot take apart", async () => {
    fakeHub({ "/circle": answers({ people: [{ line: "Ida: it has been a while" }] }) });
    await show("circle", "mini");
    expect(lines(screen.getByTestId("mini-0"))).toEqual(["Ida: it has been a while"]);
  });

  it("is not relevant when nobody is overdue", async () => {
    fakeHub({ "/circle": answers({ people: [] }) });
    await quiet("circle");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("is not relevant on other days and asks the hub nothing", async () => {
    vi.setSystemTime(MONDAY);
    const fn = fakeHub({ "/circle": answers({ people: [{ line }] }) });
    await quiet("circle");
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
    expect(calls(fn, "/circle")).toBe(0);
  });
});

async function refetch() {
  document.dispatchEvent(new Event("visibilitychange"));
  await settle();
}

describe("tripwires after a day", () => {
  const HOUR = 60 * 60_000;
  let sent: unknown[];

  const flush = async (ms = 0) => {
    for (let i = 0; i < 3; i++) await act(() => vi.advanceTimersByTimeAsync(i === 0 ? ms : 0));
  };
  const mount = async () => {
    const m = meta("tripwires");
    const result = render(
      <LayoutProvider catalog={meCatalog}>
        <PageData needsToday>
          <SectionHost meta={m} view="mini" always={false} />
          <SectionHost meta={m} view="full" always={false} />
        </PageData>
      </LayoutProvider>,
    );
    await flush();
    return result;
  };
  /** Moves the clock and lets the minute tick and the polls run. */
  const later = async (ms: number) => {
    vi.setSystemTime(new Date(Date.now() + ms));
    await flush(2 * 60_000);
  };

  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(SUNDAY);
    sent = [fired(5, "Petrol cheap"), fired(6, "Rain")];
    fakeHub({
      "/today": () => json({ ...today("2026-12-13"), tripwires: sent }),
      "POST /tripwires/5/shown": () => json({}),
      "POST /tripwires/6/shown": () => json({}),
    });
  });

  it("drops a firing 24 hours after it was shown, unless the hub still sends it", async () => {
    await mount();
    sent = [fired(6, "Rain")];
    await later(23 * HOUR);
    expect(screen.getAllByText(/Petrol cheap/)).toHaveLength(2);
    await later(2 * HOUR);
    expect(screen.queryByText(/Petrol cheap/)).toBeNull();
    expect(screen.getAllByText(/Rain/)).toHaveLength(2);
    sent = [];
    await later(HOUR);
    expect(document.querySelector(".slot")).toBeNull();
    expect(shownTripwires.size).toBe(0);
  });

  it("does not bring an old firing back on a later visit", async () => {
    const first = await mount();
    first.unmount();
    sent = [];
    vi.setSystemTime(new Date(Date.now() + 25 * HOUR));
    const again = await mount();
    expect(again.container.querySelector(".slot")).toBeNull();
  });
});

describe("copies of one section", () => {
  it("worth-it: an answer in one clears the other", async () => {
    fakeHub({
      "/worth-it/next": answers({
        card: { transaction_id: "tx1", date: "2026-12-01", amount: 450, category: "Dining", days_ago: 12 },
      }),
      "POST /worth-it/tx1": answers({}),
    });
    const { container } = await show("worth-it", "mini", "full");
    expect(container.querySelectorAll(".slot")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Yes" }));
    await settle();
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("wish: an answer clears both, and only for that due date", async () => {
    const wish = (id: number, name: string, decideOn: string) => ({
      id,
      name,
      price: 100,
      link: null,
      decide_on: decideOn,
      due: true,
      outcome: null,
    });
    const lamp = wish(2, "Lamp", "2026-12-13");
    let open = [wish(1, "Headphones", "2026-12-13"), lamp];
    fakeHub({
      "/cooling-off": () => json({ cooling_off_days: 14, saved_total: 0, open, decided: [] }),
      "POST /cooling-off/1/answer": () => {
        open = [lamp];
        return json(lamp);
      },
    });
    await show("wish", "mini", "full");
    const full = within(screen.getByTestId("full-1"));
    const headphones = () => full.queryByRole("article", { name: "Still want Headphones?" });
    fireEvent.click(within(headphones() as HTMLElement).getByRole("button", { name: "Wait" }));
    await settle();
    expect(screen.queryByText(/Headphones/)).toBeNull();
    expect(lines(screen.getByTestId("mini-0"))).toHaveLength(1);
    open = [wish(1, "Headphones", "2026-12-27"), lamp];
    await refetch();
    expect(lines(screen.getByTestId("mini-0"))).toHaveLength(2);
    expect(within(headphones() as HTMLElement).getByRole("button", { name: "Wait" })).toBeEnabled();
  });

  it("welfare: a tap clears both, and the next nudge shows again", async () => {
    const nudge = { enabled: true, state: "nudge", hours_since_last_sign: 30 };
    fakeHub({ "/welfare/status": answers(nudge), "POST /welfare/ok": answers({ ...nudge, state: "ok" }) });
    const { container } = await show("welfare", "mini", "full");
    fireEvent.click(within(screen.getByTestId("full-1")).getByRole("button", { name: "I'm fine" }));
    await settle();
    expect(container.querySelector(".slot")).toBeNull();
    await refetch();
    expect(screen.getAllByRole("button", { name: "I'm fine" })).toHaveLength(2);
  });

  it("rhythms: muting in one clears the other", async () => {
    fakeHub({
      "/rhythms/overdue": answers({
        rhythms: [{ title: "Call mum", typical_days: 7, last_seen: "2026-11-22", overdue_ratio: 3, key: "a" }],
      }),
      "POST /rhythms/a/mute": answers({}),
    });
    const { container } = await show("rhythms", "mini", "full");
    fireEvent.click(screen.getByRole("button", { name: "Mute" }));
    await settle();
    expect(container.querySelector(".slot")).toBeNull();
  });
});

describe("a muted rhythm", () => {
  const rhythm = (key: string, title: string) => ({
    title,
    typical_days: 7,
    last_seen: "2026-11-22",
    overdue_ratio: 3,
    source: "todoist",
    key,
  });
  const flush = async (ms = 0) => {
    for (let i = 0; i < 3; i++) await act(() => vi.advanceTimersByTimeAsync(i === 0 ? ms : 0));
  };

  it("shows again after two hours if the hub still sends it", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(SUNDAY);
    fakeHub({
      "/rhythms/overdue": answers({ rhythms: [rhythm("a", "Call mum"), rhythm("b", "Haircut")] }),
      "POST /rhythms/a/mute": answers({}),
    });
    render(
      <LayoutProvider catalog={meCatalog}>
        <PageData needsToday={false}>
          <SectionHost meta={meta("rhythms")} view="mini" always={false} />
          <SectionHost meta={meta("rhythms")} view="full" always={false} />
        </PageData>
      </LayoutProvider>,
    );
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "Mute" }));
    await flush();
    expect(screen.queryByText(/Call mum/)).toBeNull();
    await flush(119 * 60_000);
    expect(screen.queryByText(/Call mum/)).toBeNull();
    await flush(2 * 60_000);
    expect(screen.getAllByText(/Call mum/)).toHaveLength(2);
  });
});
