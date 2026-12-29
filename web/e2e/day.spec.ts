import { expect, test, type Page } from "@playwright/test";

import type { DayItem, Today } from "../src/api/today";
import { stubGuestOff } from "./guestOff";

// Three screen shapes: the Lenovo tablet (16:10 landscape), the iPad (squarer landscape) and a
// phone in portrait.
const SHAPES = [
  { name: "wide-16x10", width: 1920, height: 1200 },
  { name: "ipad-landscape", width: 1180, height: 820 },
  { name: "phone-portrait", width: 390, height: 844 },
];

const NOW = new Date("2026-11-23T18:42:00Z"); // 19:42 in Copenhagen
const FRESH = { available: true, as_of: "2026-11-23T18:30:00Z", stale: false };

function item(extra: Partial<DayItem> & Pick<DayItem, "id" | "title">): DayItem {
  return { kind: "event", group: "timed", start: null, end: null, priority: null, state: null, ...extra };
}

const NORMAL: Today = {
  date: "2026-11-23",
  in_window: true,
  items: [
    item({ id: "bill", kind: "task", title: "Pay bill", group: "overdue", start: "2026-11-20", priority: 3 }),
    item({ id: "holiday", title: "Holiday", group: "all_day", start: "2026-11-23", end: "2026-11-24" }),
    item({ id: "standup", title: "Standup", start: "2026-11-23T09:00:00+01:00", end: "2026-11-23T09:30:00+01:00" }),
    item({ id: "dinner", title: "Dinner", start: "2026-11-23T19:00:00+01:00", end: "2026-11-23T20:00:00+01:00" }),
    item({ id: "padel", title: "Padel with Mikkel", start: "2026-11-23T20:30:00+01:00", end: "2026-11-23T21:30:00+01:00" }),
    item({ id: "call", kind: "task", title: "Call mum", start: "2026-11-23T21:00:00+01:00", priority: 4 }),
    item({ id: "train", kind: "task", title: "Book train tickets for the long weekend in Aalborg", group: "anytime", start: "2026-11-23" }),
  ],
  tomorrow_preview: [item({ id: "dentist", title: "Dentist", start: "2026-11-24T09:15:00+01:00" })],
  weather: { temperature_c: 7.4, wind_kmh: 17.6, weather_code: 61, as_of: "2026-11-23T18:30:00Z", stale: false },
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};

async function open(page: Page, answer: Today | "down", reentry?: unknown): Promise<void> {
  await page.clock.setFixedTime(NOW); // pins Date only; timers keep running
  await page.route("**/reentry", (route) =>
    reentry === undefined ? route.abort("connectionrefused") : route.fulfill({ json: reentry }),
  );
  await page.route("**/today*", (route) =>
    answer === "down" ? route.abort("connectionrefused") : route.fulfill({ json: answer }),
  );
  await page.goto("/");
}

async function noSidewaysScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test.beforeEach(({ page }) => stubGuestOff(page));

// The narrowest phones: the long "now" line must fit without sideways scrolling.
test.describe("very narrow phone", () => {
  test.use({ viewport: { width: 320, height: 640 } });

  test("a normal day fits", async ({ page, browserName }) => {
    await open(page, NORMAL);
    await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
    await noSidewaysScroll(page);
    await page.screenshot({ path: `e2e-results/narrow-320-${browserName}.png`, fullPage: true });
  });
});

// A real phone (Chrome on Android, about 360 CSS px) with a short day: the page is shorter than
// the screen, which used to leave a big empty band above the date.
test.describe("phone with a short day", () => {
  test.use({ viewport: { width: 360, height: 800 } });

  test("content starts at the top with comfortable side margins", async ({ page, browserName }) => {
    await open(page, { ...NORMAL, items: [NORMAL.items[0]!], tomorrow_preview: [NORMAL.tomorrow_preview[0]!] });
    const clock = await page.locator(".clock").boundingBox();
    expect(clock).not.toBeNull();
    expect(clock!.y).toBeLessThan(48);
    expect(clock!.x).toBeGreaterThanOrEqual(16);
    // The date sits on one line just below the time.
    const date = await page.locator(".date").boundingBox();
    expect(date!.y).toBeGreaterThan(clock!.y + clock!.height - 1);
    expect(date!.height).toBeLessThan(2 * parseFloat(await page.locator(".date").evaluate((el) => getComputedStyle(el).lineHeight)));
    const dot = await page.locator(".tl-item").first().evaluate((el) => {
      const dotLeft = el.getBoundingClientRect().left - 1.62 * parseFloat(getComputedStyle(el).fontSize);
      return dotLeft;
    });
    expect(dot).toBeGreaterThanOrEqual(16);
    await noSidewaysScroll(page);
    await page.screenshot({ path: `e2e-results/phone-360-${browserName}.png`, fullPage: true });
  });
});

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("a normal day", async ({ page, browserName }) => {
      await open(page, NORMAL);
      await expect(page.getByText("Mon", { exact: true })).toBeVisible();
      await expect(page.getByText("23", { exact: true })).toBeVisible();
      await expect(page.getByText("November", { exact: true })).toBeVisible();
      await expect(page.getByText("Padel with Mikkel")).toBeVisible();
      await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
      await expect(page.getByText("19:42", { exact: true })).toBeVisible(); // the clock
      await expect(page.getByText("7°")).toBeVisible();
      await expect(page.getByText("Light rain")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Tomorrow" })).toBeVisible();
      await expect(page.getByText("Can't reach the hub")).toHaveCount(0);
      await noSidewaysScroll(page);
      await page.screenshot({ path: `e2e-results/day-${shape.name}-${browserName}.png`, fullPage: true });
    });

    test("an empty day", async ({ page, browserName }) => {
      await open(page, { ...NORMAL, items: [], tomorrow_preview: [] });
      await expect(page.getByText("Nothing planned")).toBeVisible();
      await noSidewaysScroll(page);
      await page.screenshot({ path: `e2e-results/empty-${shape.name}-${browserName}.png`, fullPage: true });
    });

    test("a day with only an overdue task still has the date and time line", async ({ page, browserName }) => {
      await open(page, { ...NORMAL, items: [NORMAL.items[0]!], tomorrow_preview: [] });
      await expect(page.getByText("Pay bill")).toBeVisible();
      await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
      await noSidewaysScroll(page);
      await page.screenshot({ path: `e2e-results/overdue-only-${shape.name}-${browserName}.png`, fullPage: true });
    });

    test("stale weather and calendar", async ({ page, browserName }) => {
      await open(page, {
        ...NORMAL,
        weather: { ...NORMAL.weather!, stale: true, as_of: "2026-11-23T16:30:00Z" },
        sources: {
          weather: { available: true, as_of: "2026-11-23T16:30:00Z", stale: true },
          todoist: FRESH,
          gcal: { available: true, as_of: "2026-11-23T16:30:00Z", stale: true },
        },
      });
      await expect(page.getByText("Weather: 2 h old")).toBeVisible();
      await expect(page.getByText("Calendar: 2 h old")).toBeVisible();
      await expect(page.getByText("Padel with Mikkel")).toBeVisible(); // stale data stays visible
      await noSidewaysScroll(page);
      await page.screenshot({ path: `e2e-results/stale-${shape.name}-${browserName}.png`, fullPage: true });
    });

    test("the hub is down", async ({ page, browserName }) => {
      await open(page, "down");
      await expect(page.getByRole("alert")).toContainText("Can't reach the hub");
      await expect(page.getByText("Nothing planned")).toHaveCount(0);
      await noSidewaysScroll(page);
      await page.screenshot({ path: `e2e-results/down-${shape.name}-${browserName}.png`, fullPage: true });
    });
  });
}

const AWAY = { start: "2026-11-30T00:00:00+01:00", end: "2026-12-07T00:00:00+01:00", source: "calendar", title: "Ferie" };
const BACK = {
  state: "back",
  window: AWAY,
  day_one: true,
  before: null,
  back: {
    lines: [{ kind: "loan", title: "Dune", day: "2026-11-22", reason: "overdue" }],
    hidden_overdue: 1,
    show_all: [
      { kind: "loan", title: "Dune", day: "2026-11-22", reason: "overdue" },
      { kind: "task", title: "Pay bill", day: "2026-11-20", reason: "overdue" },
    ],
  },
};

for (const shape of SHAPES) {
  test.describe(`re-entry cards, ${shape.name}`, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("welcome back shows, expands and stays dismissed after reload", async ({ page }) => {
      await open(page, NORMAL, BACK);
      await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
      await expect(page.getByText("Pay bill", { exact: true })).toHaveCount(1); // the day's own task only
      await page.getByRole("button", { name: /Show all overdue/ }).click();
      await expect(page.getByText(/Pay bill/)).toHaveCount(2);
      await noSidewaysScroll(page);
      await page.getByRole("button", { name: "Dismiss" }).click();
      await expect(page.getByRole("heading", { name: "Welcome back" })).toHaveCount(0);
      await page.reload();
      await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Welcome back" })).toHaveCount(0);
    });

    test("before you go shows the list", async ({ page }) => {
      const before = {
        state: "before",
        window: AWAY,
        day_one: false,
        before: { loans: [{ kind: "loan", title: "Dune", day: "2026-11-30", reason: null }], birthdays: [], tasks: [], weather: null },
        back: null,
      };
      await open(page, NORMAL, before);
      await expect(page.getByRole("heading", { name: "Before you go" })).toBeVisible();
      await noSidewaysScroll(page);
    });

    test("nothing shows when the state is none", async ({ page }) => {
      await open(page, NORMAL, { state: "none", window: null, day_one: false, before: null, back: null });
      await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
      await expect(page.getByRole("heading", { name: /Welcome back|Before you go/ })).toHaveCount(0);
    });
  });
}

for (const shape of SHAPES) {
  test.describe(`fjord line, ${shape.name}`, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    const FJORD = { status: "ok", level_cm: 112, unusual: true, line: "High water in the fjord: +112 cm at Alborg Ost" };

    test("shows when the level is unusual", async ({ page }) => {
      await page.route("**/fjord", (route) => route.fulfill({ json: FJORD }));
      await open(page, NORMAL);
      await expect(page.getByText("High water in the fjord: +112 cm at Alborg Ost")).toBeVisible();
      await noSidewaysScroll(page);
    });

    test("is hidden when the level is normal or the data is stale", async ({ page }) => {
      await page.route("**/fjord", (route) =>
        route.fulfill({ json: { status: "ok", level_cm: 20, unusual: false, line: null } }),
      );
      await open(page, NORMAL);
      await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
      await expect(page.getByText(/High water in the fjord/)).toHaveCount(0);
      await page.unroute("**/fjord");
      await page.route("**/fjord", (route) => route.fulfill({ json: { ...FJORD, status: "stale", unusual: false, line: null } }));
      await page.reload();
      await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
      await expect(page.getByText(/High water in the fjord/)).toHaveCount(0);
    });
  });
}

const MARGIN = {
  days: ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"].map((day) => ({
    day,
    free_minutes: 120,
    busy_minutes: 720,
  })),
  total_minutes: 840,
  baseline_minutes: 1260,
  history_weeks: 8,
  squeezed: true,
  overloaded_day: "2026-12-01",
  blockers: [{ title: "Workshop", minutes: 240, day: "2026-12-01" }],
  candidates: [{ kind: "task", title: "Sort photos", reason: "postponed 4 times", day: null }],
};

// Week-ahead card: Sunday from 18:00 and Thursday only (the clock is pinned per test).
for (const shape of SHAPES) {
  test.describe(`week margin card, ${shape.name}`, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    const showsAt = async (page: Page, at: string, margin: unknown = MARGIN) => {
      await page.route("**/week-margin", (route) => route.fulfill({ json: margin }));
      await open(page, NORMAL);
      await page.clock.setFixedTime(new Date(at));
      await page.reload();
    };

    for (const [name, at] of [
      ["Sunday evening", "2026-11-29T18:42:00Z"],
      ["Thursday", "2026-12-03T12:00:00Z"],
    ] as const) {
      test(`shows on ${name}`, async ({ page }) => {
        await showsAt(page, at);
        await expect(page.getByText("Tight week: 14 h free, a normal week has 21 h")).toBeVisible();
        await expect(page.getByText("Eating it: Workshop (Tue, 4 h)")).toBeVisible();
        await noSidewaysScroll(page);
      });
    }

    for (const [name, at] of [
      ["Sunday morning", "2026-11-29T07:00:00Z"],
      ["Monday", "2026-11-30T18:42:00Z"],
      ["Wednesday", "2026-12-02T12:00:00Z"],
      ["Friday", "2026-12-04T12:00:00Z"],
    ] as const) {
      test(`is hidden on ${name}`, async ({ page }) => {
        await showsAt(page, at);
        await expect(page.getByText(/a normal week has/)).toHaveCount(0);
      });
    }

    test("is hidden on Thursday without a verdict", async ({ page }) => {
      await showsAt(page, "2026-12-03T12:00:00Z", { ...MARGIN, squeezed: null, baseline_minutes: null });
      await expect(page.getByText(/a normal week has/)).toHaveCount(0);
    });
  });
}

test("reloads itself when the hub serves a new build", async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.route("**/today*", (route) => route.fulfill({ json: NORMAL }));
  let pageLoads = 0;
  await page.route("**/", async (route) => {
    const request = route.request();
    if (request.resourceType() === "document") pageLoads += 1;
    const response = await route.fetch();
    const html = await response.text();
    // The background check (a fetch) sees a new build; the document load itself is unchanged.
    const body =
      request.resourceType() === "fetch"
        ? html.replace(/index-[\w-]+\.js/, "index-NEWBUILD.js")
        : html;
    await route.fulfill({ response, body });
  });
  await page.goto("/");
  await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
  expect(pageLoads).toBe(1);
  await page.clock.runFor("06:00"); // past the 5 minute check
  await page.clock.runFor("01:00"); // and the quiet period
  await expect.poll(() => pageLoads).toBe(2);
});

test.describe("papercut button", () => {
  test("one tap on the Day screen posts a papercut with context", async ({ page }) => {
    const posted: unknown[] = [];
    await page.route("**/papercuts", (route) => {
      posted.push(route.request().postDataJSON());
      return route.fulfill({ status: 201, json: {} });
    });
    await open(page, NORMAL);
    await page.getByRole("button", { name: "Papercut" }).click();
    await expect(page.getByRole("status")).toHaveText("Papercut logged");
    expect(posted).toHaveLength(1);
    expect(posted[0]).toMatchObject({ screen: "day", device_kind: "laptop" });
  });

  test("is hidden once the device is marked as the wall tablet", async ({ page }) => {
    await page.route("**/today*", (route) => route.abort("connectionrefused"));
    await page.goto("/?device=kiosk");
    await expect(page.getByText("Papercut", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Papercut" })).toHaveCount(0);
  });
});
