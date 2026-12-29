import { act, cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { resetSession } from "../../api/awaySession";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle, type Handler } from "../testHub";
import type { View } from "../types";
import { upkeepCatalog } from "./catalog";
import { resetHandled } from "./handled";

const NIGHT = {
  since: "2026-12-28T00:00:00Z",
  until: "2026-12-29T08:00:00Z",
  shipped: [{ kind: "pr", number: 7, title: "Fix the thing", at: "2026-12-29T01:00:00Z", page: "github" }],
  new_records: [],
  failing: [{ page: "gcal", error: "boom", since: "2026-12-29T07:00:00+01:00" }],
  recovered: [],
  field_warnings: [],
};

const WINDOW = { start: "2026-12-30T06:00:00+01:00", end: "2027-01-06T18:00:00+01:00", source: "calendar", title: "Trip" };
const entry = (kind: string, title: string, reason: string | null = null, day = "2026-12-31") => ({ kind, title, day, reason });
const BEFORE = {
  state: "before",
  window: WINDOW,
  day_one: false,
  before: { loans: [entry("loan", "City of dragons")], birthdays: [entry("birthday", "Anna")], tasks: [], weather: null },
  back: null,
};
const LONG_BEFORE = {
  ...BEFORE,
  before: { ...BEFORE.before, tasks: ["One", "Two", "Three", "Four"].map((t) => entry("task", t)) },
};
// As reentry.py builds it: overdue tasks never get a line, they are counted and listed in show_all.
const OVERDUE = ["Call bank", "Water plants", "Post form"].map((t) => entry("task", t, "overdue", "2026-12-20"));
const LINES = [entry("loan", "Dune", "overdue", "2026-12-22"), entry("task", "Pay bill", "due_today", "2026-12-29")];
const BACK = {
  state: "back",
  window: { ...WINDOW, start: "2026-12-19T06:00:00+01:00", end: "2026-12-28T18:00:00+01:00" },
  day_one: false,
  before: null,
  back: { lines: LINES, hidden_overdue: 3, show_all: [...OVERDUE, ...LINES] },
};
const backWith = (lines: ReturnType<typeof entry>[], hidden: number) => ({
  ...BACK,
  back: { lines, hidden_overdue: hidden, show_all: [...OVERDUE.slice(0, hidden), ...lines] },
});

const task = (id: string) => ({ id, content: `Task ${id}`, due: null, priority: 1, labels: [], suggested: "2026-12-30" });
const triage = (...ids: string[]) => ({
  tasks: ids.map(task),
  shortcuts: { tomorrow: "2026-12-30", weekend: "2027-01-02", next_week: "2027-01-04" },
  stale: false,
  trigger_time: "16:30",
  tomorrow_first: null,
});

const date = (id: string, title: string, days: number, over: Record<string, unknown> = {}) => ({
  id,
  title,
  url: "",
  date: "2027-01-08",
  days_until: days,
  approx: false,
  ...over,
});
const ALMANAC = { items: [date("tax", "Tax return", 10), date("car", "Car tax", 12, { date: "2027-01-10", approx: true })] };

const fact = (key: string, label: string) => ({
  key,
  label,
  where: "settings",
  where_detail: "",
  settings: [],
  dependents: ["weather"],
  review_interval_days: 90,
  last_confirmed_at: null,
  due_at: "2026-12-01",
  values: ["home_lat: 55.68"],
  due: true,
});

const GRAVE = {
  tasks: [
    { id: "g1", content: "Sort the attic", postponements: 6, labels: [] },
    { id: "g2", content: "Call bank", postponements: 3, labels: [] },
  ],
  by_label: [],
};

const launch = (name: string, dark_days: number) => ({
  name,
  missing: [`${name}_key`],
  dark_days,
  regressed: false,
  owner_step: `Set ${name}.`,
  issue: null,
});
const DARK = {
  total: "4 built but not running; longest dark 41 days",
  parked: 0,
  entries: [launch("storygraph", 3), launch("garmin", 41), launch("strava", 9), launch("simkl", 2)],
};

const ok = (body: unknown): Handler => () => json(body);

async function show(id: string, view: View, handlers: Record<string, Handler>, always = false) {
  const meta = upkeepCatalog.find((m) => m.id === id)!;
  const hub = fakeHub(handlers);
  const result = await renderWith(
    upkeepCatalog,
    <PageData needsToday={false}>
      <SectionHost meta={meta} view={view} always={always} />
    </PageData>,
  );
  await settle();
  return { hub, ...result };
}

const slot = (container: HTMLElement) => container.querySelector("[data-slot]");
const lines = (container: HTMLElement) => Array.from(container.querySelectorAll(".mini-line"), (p) => p.textContent);
const click = async (name: string) => {
  await userEvent.click(screen.getByRole("button", { name }));
  await settle();
};

beforeAll(async () => {
  await Promise.all(upkeepCatalog.map((m) => m.load()));
});
beforeEach(() => {
  localStorage.clear();
  resetSession();
  resetHandled();
  localStorage.setItem("night-shift-last-active", "2026-12-01T10:00:00.000Z");
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("catalog", () => {
  it("lists the group in the page's order with its flags", () => {
    expect(upkeepCatalog.map((m) => [m.id, m.private, m.area, m.folds === true])).toEqual([
      ["night-shift", true, "upkeep", false],
      ["reentry", true, "upkeep", true],
      ["triage", true, "upkeep", false],
      ["almanac", false, "upkeep", true],
      ["facts", true, "upkeep", true],
      ["graveyard", true, "upkeep", true],
      ["dark-launches", true, "upkeep", false],
    ]);
  });
});

describe("night-shift", () => {
  const hub = { "/night-shift": ok(NIGHT) };

  it("mini says what needs attention, without a dismiss button", async () => {
    const { container } = await show("night-shift", "mini", hub);
    expect(lines(container)).toEqual(["1 merged, 1 hiccup", "Trouble: gcal", "Details"]);
    expect(screen.getByRole("link", { name: "Details" })).toHaveAttribute("href", "#/away/details");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("mini does not name a source that has recovered", async () => {
    const recovered = [
      { page: "gcal", error: "boom", failed_at: "2026-12-29T01:00:00+01:00", recovered_at: "2026-12-29T02:00:00+01:00" },
    ];
    const { container } = await show("night-shift", "mini", { "/night-shift": ok({ ...NIGHT, failing: [], recovered }) });
    expect(lines(container)).toEqual(["1 merged, 1 hiccup", "Details"]);
  });

  it.each(["medium", "full"] as const)("%s is today's line and dismissing removes the section", async (view) => {
    const { container } = await show("night-shift", view, hub);
    expect(screen.getByText("While you were away: 1 merged, 1 hiccup")).toBeInTheDocument();
    await click("Dismiss");
    expect(slot(container)).toBeNull();
  });

  it("is not there when this browser was just used", async () => {
    localStorage.setItem("night-shift-last-active", new Date().toISOString());
    const { container } = await show("night-shift", "medium", hub);
    expect(slot(container)).toBeNull();
  });

  it("is not there when nothing needs attention", async () => {
    const { container } = await show("night-shift", "mini", { "/night-shift": ok({ ...NIGHT, shipped: [], failing: [] }) });
    expect(slot(container)).toBeNull();
  });
});

describe("reentry", () => {
  it("mini names what falls due before a trip", async () => {
    const { container } = await show("reentry", "mini", { "/reentry": ok(LONG_BEFORE) });
    expect(screen.getByRole("heading", { name: "Before you go" })).toBeInTheDocument();
    expect(lines(container)).toEqual(["City of dragons, due 31 Dec", "Anna, birthday 31 Dec", "+4 more"]);
  });

  it("mini names what waits after a trip", async () => {
    const { container } = await show("reentry", "mini", { "/reentry": ok(BACK) });
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
    expect(lines(container)).toEqual(["Dune, overdue", "Pay bill, due today", "+3 overdue"]);
    expect(screen.queryByRole("button")).toBeNull();
  });

  const more = [
    entry("reservation", "Emma", "ready"),
    entry("loan", "Ilium", "due_soon"),
    entry("birthday", "Anna", "missed", "2026-12-21"),
    entry("birthday", "Bo", "soon"),
  ];

  it.each([
    [backWith(more.slice(0, 3), 2), ["Emma, ready to pick up", "Ilium, due soon", "+1 more, 2 overdue"]],
    [backWith(more.slice(2), 0), ["Anna, birthday missed", "Bo, birthday coming up"]],
    [backWith(more.slice(0, 3), 0), ["Emma, ready to pick up", "Ilium, due soon", "+1 more"]],
    [backWith([], 3), ["3 overdue"]],
  ])("mini counts what is left out apart from the overdue (%#)", async (body, expected) => {
    const { container } = await show("reentry", "mini", { "/reentry": ok(body) });
    expect(lines(container)).toEqual(expected);
  });

  it("mini says when nothing falls due", async () => {
    const empty = { ...BEFORE, before: { loans: [], birthdays: [], tasks: [], weather: null } };
    const { container } = await show("reentry", "mini", { "/reentry": ok(empty) });
    expect(lines(container)).toEqual(["Nothing falls due"]);
  });

  it("medium is today's card when it is short", async () => {
    await show("reentry", "medium", { "/reentry": ok(BEFORE) });
    expect(screen.getByRole("heading", { name: "Library" })).toBeInTheDocument();
    expect(screen.getByText("City of dragons")).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("medium cuts a long list and links to the full view", async () => {
    const { container } = await show("reentry", "medium", { "/reentry": ok(LONG_BEFORE) });
    expect(screen.getByText("Two")).toBeInTheDocument();
    expect(screen.queryByText("Three")).toBeNull();
    expect(screen.getByRole("link", { name: "2 more" })).toHaveAttribute("href", "#/x/reentry");
    await click("Dismiss");
    expect(slot(container)).toBeNull();
  });

  it("full is today's card and dismissing removes the section, also after a reload", async () => {
    const first = await show("reentry", "full", { "/reentry": ok(LONG_BEFORE) });
    expect(screen.getByText("Four")).toBeInTheDocument();
    await click("Dismiss");
    expect(slot(first.container)).toBeNull();
    first.unmount();
    resetHandled();
    const again = await show("reentry", "mini", { "/reentry": ok(LONG_BEFORE) });
    expect(slot(again.container)).toBeNull();
  });

  it.each([
    ["none", { ...BEFORE, state: "none" }],
    ["away", { ...BEFORE, state: "away" }],
    ["back with nothing", { ...BACK, back: { lines: [], hidden_overdue: 0, show_all: [] } }],
  ])("is not there when %s", async (_name, body) => {
    const { container } = await show("reentry", "mini", { "/reentry": ok(body) });
    expect(slot(container)).toBeNull();
  });
});

describe("triage", () => {
  it.each(["mini", "medium"] as const)("%s links the waiting tasks to the triage page", async (view) => {
    await show("triage", view, { "/tasks/triage": ok(triage("1", "2", "3")) });
    const name = view === "mini" ? "3 tasks wait" : "Triage (3)";
    expect(screen.getByRole("link", { name })).toHaveAttribute("href", "#/triage");
    expect(screen.queryByRole("link", { name: /^Open/ })).toBeNull();
  });

  it("mini counts one task in the singular", async () => {
    await show("triage", "mini", { "/tasks/triage": ok(triage("1")) });
    expect(screen.getByRole("link", { name: "1 task waits" })).toBeInTheDocument();
  });

  it("full is today's link", async () => {
    await show("triage", "full", { "/tasks/triage": ok(triage("1")) });
    expect(screen.getByRole("navigation", { name: "Triage" })).toHaveTextContent("Triage (1)");
  });

  it("is not there without tasks", async () => {
    const { container } = await show("triage", "mini", { "/tasks/triage": ok(triage()) });
    expect(slot(container)).toBeNull();
  });
});

describe("almanac", () => {
  const hub: Record<string, Handler> = {
    "/almanac": ok(ALMANAC),
    "POST /almanac/tax/dismiss": ok({}),
    "POST /almanac/car/snooze": ok({}),
  };

  it("mini gives the next two dates with their titles", async () => {
    const { container } = await show("almanac", "mini", hub);
    expect(lines(container)).toEqual(["8 Jan: Tax return", "about 10 Jan: Car tax"]);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is today's card and goes once every date is handled", async (view) => {
    const { container, hub: fetched } = await show("almanac", view, hub);
    expect(screen.getByRole("region", { name: "Coming admin dates" })).toHaveTextContent("Tax return (in 10 days)");
    await userEvent.click(screen.getAllByRole("button", { name: "Dismiss" })[0]!);
    await settle();
    expect(screen.queryByText("Tax return")).toBeNull();
    await click("Snooze");
    expect(calls(fetched, "/almanac/car/snooze")).toBe(1);
    expect(slot(container)).toBeNull();
  });

  it("is not there without a date inside the window", async () => {
    const { container } = await show("almanac", "mini", { "/almanac": ok({ items: [date("far", "Far off", 40)] }) });
    expect(slot(container)).toBeNull();
  });
});

describe("facts", () => {
  const hub: Record<string, Handler> = {
    "/facts": ok({ facts: [fact("home", "Home is in Aarhus"), fact("work", "Work is in town")] }),
    "POST /facts/home/confirm": ok({}),
    "POST /facts/work/confirm": ok({}),
  };

  it("mini names the fact to confirm and links to the full view", async () => {
    const { container } = await show("facts", "mini", hub);
    expect(lines(container)).toEqual(["Home is in Aarhus", "+1 more", "Check it"]);
    expect(screen.getByRole("link", { name: "Check it" })).toHaveAttribute("href", "#/x/facts");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is today's card and goes once all are confirmed", async (view) => {
    const { container } = await show("facts", view, hub);
    expect(screen.getByRole("region", { name: "Still true?" })).toHaveTextContent("Home is in Aarhus");
    await click("Yes");
    expect(screen.getByRole("region", { name: "Still true?" })).toHaveTextContent("Work is in town");
    await click("Yes");
    expect(slot(container)).toBeNull();
  });

  it("is not there when nothing is due", async () => {
    const { container } = await show("facts", "mini", { "/facts": ok({ facts: [] }) });
    expect(slot(container)).toBeNull();
  });
});

describe("graveyard", () => {
  const hub: Record<string, Handler> = {
    "/tasks/graveyard": ok(GRAVE),
    "POST /tasks/g1/bury": ok({}),
    "POST /tasks/g2/complete": ok({}),
  };

  it("mini gives the count and the most postponed task", async () => {
    const { container } = await show("graveyard", "mini", {
      "/tasks/graveyard": ok({ ...GRAVE, tasks: [...GRAVE.tasks].reverse() }),
    });
    expect(lines(container)).toEqual(["2 tasks keep moving", "Sort the attic, moved 6 times"]);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("mini does not pass the hub's limit of five off as the count", async () => {
    const tasks = [1, 2, 3, 4, 5].map((n) => ({ id: `t${n}`, content: `Chore ${n}`, postponements: n, labels: [] }));
    const { container } = await show("graveyard", "mini", { "/tasks/graveyard": ok({ tasks, by_label: [] }) });
    expect(lines(container)).toEqual(["5 or more tasks keep moving", "Chore 5, moved 5 times"]);
  });

  it.each(["medium", "full"] as const)("%s is today's card and goes once every task is handled", async (view) => {
    const { container } = await show("graveyard", view, hub);
    await userEvent.click(screen.getByRole("button", { name: /keep postponing/i }));
    await click("Bury Sort the attic");
    expect(screen.queryByText("Sort the attic")).toBeNull();
    expect(screen.getByText("Call bank")).toBeVisible();
    await click("Complete Call bank");
    expect(slot(container)).toBeNull();
  });

  it("is not there when nothing is stuck", async () => {
    const { container } = await show("graveyard", "mini", { "/tasks/graveyard": ok({ tasks: [], by_label: [] }) });
    expect(slot(container)).toBeNull();
  });
});

describe("dark-launches", () => {
  const hub = { "/dark-launches": ok(DARK) };

  it("mini gives the count and the longest dark one", async () => {
    const { container } = await show("dark-launches", "mini", hub);
    expect(lines(container)).toEqual(["4 features built, not running", "Longest: garmin, 41 days"]);
  });

  it("medium lists the three longest and links to the full view", async () => {
    await show("dark-launches", "medium", hub);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(["garmin, dark 41 days", "strava, dark 9 days", "storygraph, dark 3 days"]);
    expect(screen.getByRole("link", { name: "All 4 with what is missing" })).toHaveAttribute("href", "#/x/dark-launches");
  });

  it("full is today's card and asks the hub once", async () => {
    const { hub: fetched } = await show("dark-launches", "full", hub);
    expect(screen.getByText(DARK.total)).toBeInTheDocument();
    expect(screen.getByText(/Set garmin\./)).toBeInTheDocument();
    expect(calls(fetched, "/dark-launches")).toBe(1);
  });

  it("is not there without entries", async () => {
    const { container } = await show("dark-launches", "mini", {
      "/dark-launches": ok({ entries: [], parked: 2, total: "Nothing is waiting." }),
    });
    expect(slot(container)).toBeNull();
  });
});

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

/** Fake timers that still let the settle() ticks through. */
const fakeClock = () => vi.useFakeTimers({ shouldAdvanceTime: true });
const later = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
  await settle();
};

describe("on a screen that never reloads", () => {
  const almanacHub: Record<string, Handler> = {
    "/almanac": ok(ALMANAC),
    "POST /almanac/tax/dismiss": ok({}),
    "POST /almanac/car/snooze": ok({}),
  };

  it("a snoozed date returns when the hub sends it again later", async () => {
    fakeClock();
    await show("almanac", "full", almanacHub);
    await userEvent.click(screen.getAllByRole("button", { name: "Snooze" })[1]!);
    await settle();
    expect(screen.queryByText("Car tax")).toBeNull();
    await later(HOUR);
    expect(screen.queryByText("Car tax")).toBeNull();
    await later(HOUR + MINUTE);
    expect(screen.getByText("Car tax")).toBeInTheDocument();
  });

  it("a section emptied by dismissing returns when the hub sends dates again", async () => {
    fakeClock();
    const { container } = await show("almanac", "medium", { ...almanacHub, "/almanac": ok({ items: [ALMANAC.items[0]] }) });
    await click("Dismiss");
    expect(slot(container)).toBeNull();
    await later(2 * HOUR + MINUTE);
    expect(screen.getByText("Tax return")).toBeInTheDocument();
  });

  it("a confirmed fact returns when it is due again", async () => {
    fakeClock();
    await show("facts", "full", {
      "/facts": ok({ facts: [fact("home", "Home is in Aarhus"), fact("work", "Work is in town")] }),
      "POST /facts/home/confirm": ok({}),
    });
    await click("Yes");
    expect(screen.queryByText("Home is in Aarhus")).toBeNull();
    await later(2 * HOUR + MINUTE);
    expect(screen.getByText("Home is in Aarhus")).toBeInTheDocument();
  });

  it("a buried task returns when the hub still lists it", async () => {
    fakeClock();
    await show("graveyard", "full", { "/tasks/graveyard": ok(GRAVE), "POST /tasks/g1/bury": ok({}) });
    await userEvent.click(screen.getByRole("button", { name: /keep postponing/i }));
    await click("Bury Sort the attic");
    expect(screen.queryByText("Sort the attic")).toBeNull();
    await later(2 * HOUR + MINUTE);
    expect(screen.getByText("Sort the attic")).toBeInTheDocument();
  });

  it("a dismissed absence stays gone, and a later one shows", async () => {
    fakeClock();
    const hub = { "/night-shift": ok(NIGHT) };
    const first = await show("night-shift", "full", hub);
    await click("Dismiss");
    await later(31 * MINUTE);
    expect(slot(first.container)).toBeNull();
    await later(3 * HOUR);
    expect(slot(first.container)).toBeNull();
    first.unmount();
    const same = await show("night-shift", "mini", hub);
    expect(slot(same.container)).toBeNull();
    same.unmount();

    // A new away session: the screen was last used at another time.
    resetSession();
    localStorage.setItem("night-shift-last-active", new Date(Date.now() - 7 * HOUR).toISOString());
    const next = await show("night-shift", "mini", hub);
    expect(slot(next.container)).not.toBeNull();
  });

  it("built-but-not-running is asked again every hour and when the page is shown", async () => {
    fakeClock();
    let body: unknown = DARK;
    let down = false;
    const { hub } = await show("dark-launches", "mini", {
      "/dark-launches": () => (down ? json({}, 500) : json(body)),
    });
    body = { ...DARK, entries: [launch("garmin", 42)] };
    await later(HOUR);
    expect(lines(document.body)).toEqual(["1 feature built, not running", "Longest: garmin, 42 days"]);
    down = true;
    await later(HOUR);
    expect(lines(document.body)).toEqual(["1 feature built, not running", "Longest: garmin, 42 days"]);
    const before = calls(hub, "/dark-launches");
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await settle();
    expect(calls(hub, "/dark-launches")).toBe(before + 1);
  });
});
