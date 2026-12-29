import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PageData, PreviewContext, useDay } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, docOf, fake, fakeHub, hubDoc, json, place, renderWith, settle, today } from "../testHub";
import type { View } from "../types";
import { resetAnswered } from "../answered";
import { frontCatalog } from "./catalog";
import { body, meta, preload, show } from "./testFront";

preload();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 29, 12, 0, 0));
  window.localStorage.clear();
});
afterEach(() => {
  resetAnswered();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
const GUEST_ON = body({ active: true, reason: "manual", until: null });
const VIEWS = ["mini", "medium", "full"] as const;

function NextDay() {
  const { setOffset } = useDay();
  return <button onClick={() => setOffset(1)}>go tomorrow</button>;
}

async function onTomorrow(id: string, view: View) {
  await renderWith(
    frontCatalog,
    <PageData needsToday>
      <NextDay />
      <SectionHost meta={meta(id)} view={view} always />
    </PageData>,
  );
  fireEvent.click(screen.getByRole("button", { name: "go tomorrow" }));
  await settle();
}

describe.each(VIEWS)("standing orders %s", (view) => {
  it("counts the promises that are not armed", async () => {
    fakeHub({ "/standing-orders": body({ groups: [], not_armed: 2 }) });
    await show("standing-orders", view);
    expect(screen.getByRole("link", { name: "2 promises are not armed" })).toHaveAttribute("href", "#/s/standing-orders");
  });

  it.each([
    ["a guest", GUEST_ON],
    ["a screen not yet known to be the owner's", () => new Promise<Response>(() => {})],
  ])("gives %s the line without a link", async (_who, guest) => {
    fakeHub({ "/guest-mode": guest, "/standing-orders": body({ groups: [], not_armed: 1 }) });
    await show("standing-orders", view);
    expect(screen.getByText("1 promise is not armed")).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("is not relevant when all are armed", async () => {
    fakeHub({ "/standing-orders": body({ groups: [], not_armed: 0 }) });
    await show("standing-orders", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe.each(VIEWS)("search %s", (view) => {
  it("shows the search field", async () => {
    fakeHub();
    await show("search", view);
    expect(screen.getByRole("searchbox", { name: "Search the hub" })).toBeInTheDocument();
  });
});

describe("search shortcut", () => {
  it("is taken by only one of two copies", async () => {
    fakeHub();
    await renderWith(
      frontCatalog,
      <PageData needsToday={false}>
        <SectionHost meta={meta("search")} view="mini" always={false} />
        <SectionHost meta={meta("search")} view="medium" always={false} />
      </PageData>,
    );
    const focus = vi.spyOn(HTMLInputElement.prototype, "focus");
    fireEvent.keyDown(document.body, { key: "/" });
    expect(focus).toHaveBeenCalledTimes(1);
    focus.mockRestore();
  });
});

const BRIEF = {
  date: "2026-12-29",
  text: "First up: 09:00 Standup.\nMore",
  as_of: "2026-12-29T05:00:00Z",
  sections: {
    lead: "First up: 09:00 Quarterly planning with the whole team about next year's budget and the move to the new office.",
    weather: null,
    schedule: [{ time: "09:00", title: "Quarterly planning", kind: "event" }],
    heads_up: [],
  },
};

describe("brief", () => {
  it("mini shows the lead cut at a word", async () => {
    fakeHub({ "/brief": body(BRIEF) });
    await show("brief", "mini");
    expect(screen.getByRole("heading", { name: "Daily brief" })).toBeInTheDocument();
    expect(screen.getByText("First up: 09:00 Quarterly planning with the whole team about next year's budget and the…")).toBeInTheDocument();
  });

  it.each(["medium", "full"] as const)("%s is today's card", async (view) => {
    fakeHub({ "/brief": body(BRIEF) });
    await show("brief", view);
    expect(screen.getByText(BRIEF.sections.lead)).toBeInTheDocument();
    expect(screen.getByText("More")).toBeInTheDocument();
  });

  it.each(VIEWS)("%s is not relevant on another day", async (view) => {
    fakeHub({ "/brief": body(BRIEF) });
    await onTomorrow("brief", view);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

const ATTENTION = {
  items: [
    { id: "birthday", text: "Mia's birthday is tomorrow", topic: "me" },
    { id: "almanac", text: "VAT is due in 3 days", topic: "upkeep" },
  ],
};

describe.each(VIEWS)("attention %s", (view) => {
  it("shows the most urgent item and the count of the rest", async () => {
    fakeHub({ "/attention": body(ATTENTION) });
    await show("attention", view);
    expect(screen.getByRole("link", { name: "Mia's birthday is tomorrow" })).toHaveAttribute("href", "#/t/me");
    expect(screen.getByText("+1 more")).toBeInTheDocument();
  });

  it("leaves private items out for guests", async () => {
    fakeHub({ "/attention": body(ATTENTION), "/guest-mode": GUEST_ON });
    await show("attention", view);
    expect(screen.getByRole("link", { name: "VAT is due in 3 days" })).toBeInTheDocument();
    expect(screen.queryByText("Mia's birthday is tomorrow")).toBeNull();
    expect(screen.queryByText(/more/)).toBeNull();
  });

  it("leaves private items out while guest status is unknown", async () => {
    fakeHub({ "/attention": body(ATTENTION), "/guest-mode": () => json({}, 500) });
    await show("attention", view);
    expect(screen.getByRole("link", { name: "VAT is due in 3 days" })).toBeInTheDocument();
    expect(screen.queryByText("Mia's birthday is tomorrow")).toBeNull();
  });

  it("is not relevant with nothing to say", async () => {
    fakeHub({ "/attention": body({ items: [] }) });
    await show("attention", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("is not relevant on another day", async () => {
    fakeHub({ "/attention": body(ATTENTION) });
    await onTomorrow("attention", view);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("attention at start", () => {
  it("asks the hub once: learning that guest mode is off is not a change", async () => {
    const hub = fakeHub({ "/attention": body(ATTENTION) });
    await show("attention", "medium");
    expect(calls(hub, "/attention")).toBe(1);
  });
});

const OFFER = { offer: { id: 7, kind: "goal", name: "Run", message: "Restart 'Run' at half the old target?" } };

describe("fresh start", () => {
  it("mini names what has lapsed", async () => {
    fakeHub({ "/fresh-start": body(OFFER) });
    await show("fresh-start", "mini");
    expect(screen.getByText("Run")).toBeInTheDocument();
    expect(screen.getByText("Lapsed goal: restart smaller or drop it")).toBeInTheDocument();
  });

  it("leaves both copies once one is answered", async () => {
    fakeHub({ "/fresh-start": body(OFFER), "POST /fresh-start/7/drop": () => json({}) });
    await renderWith(
      frontCatalog,
      <PageData needsToday={false}>
        <SectionHost meta={meta("fresh-start")} view="mini" always={false} />
        <SectionHost meta={meta("fresh-start")} view="medium" always={false} />
      </PageData>,
    );
    expect(document.querySelectorAll('[data-slot="fresh-start"]')).toHaveLength(2);
    await user().click(screen.getByRole("button", { name: "Let it go" }));
    await settle();
    expect(document.querySelector('[data-slot="fresh-start"]')).toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is today's card and goes away once answered", async (view) => {
    let offer: unknown = OFFER;
    fakeHub({
      "/fresh-start": () => json(offer),
      "POST /fresh-start/7/drop": () => {
        offer = { offer: null };
        return json({});
      },
    });
    await show("fresh-start", view);
    expect(screen.getByText("Restart 'Run' at half the old target?")).toBeInTheDocument();
    await user().click(screen.getByRole("button", { name: "Let it go" }));
    await settle();
    expect(document.querySelector('[data-slot="fresh-start"]')).toBeNull();
  });

  it.each(VIEWS)("%s is not relevant without an offer", async (view) => {
    fakeHub({ "/fresh-start": body({ offer: null }) });
    await show("fresh-start", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it.each(VIEWS)("%s is not relevant on another day", async (view) => {
    fakeHub({ "/fresh-start": body(OFFER) });
    await onTomorrow("fresh-start", view);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe.each(VIEWS)("guest chip %s", (view) => {
  it("turns guest mode on and off", async () => {
    let on = false;
    const hub = fakeHub({
      "/guest-mode": () => json({ active: on, reason: null, until: null }),
      "POST /guest-mode": (_url, init) => {
        on = (JSON.parse(String(init?.body)) as { on: boolean }).on;
        return json({ active: on, reason: "manual", until: null });
      },
    });
    await show("guest-chip", view);
    await user().click(screen.getByRole("button", { name: "Guests" }));
    await settle();
    expect(screen.getByRole("button", { name: "Guests: off" })).toBeInTheDocument();
    if (view === "mini") expect(screen.getByText("Guest mode is on")).toBeInTheDocument();
    expect(calls(hub, "/guest-mode")).toBeGreaterThan(1);
  });

  it("only offers to turn it on while the status is unknown", async () => {
    const posts: string[] = [];
    fakeHub({
      "/guest-mode": () => json({}, 500),
      "POST /guest-mode": (_url, init) => {
        posts.push(String(init?.body));
        return json({ active: true, reason: "manual", until: null });
      },
    });
    await show("guest-chip", view);
    if (view === "mini") expect(screen.getByText("Guest mode unknown")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guests: off" })).toBeNull();
    await user().click(screen.getByRole("button", { name: "Guests" }));
    expect(posts).toEqual(['{"on":true}']);
  });
});

const item = (id: string, title: string, start: string) => ({
  kind: "event", id, title, group: "timed", start, end: null, priority: null, state: null,
});

describe("tomorrow preview", () => {
  const DATA = {
    ...today(),
    tomorrow_preview: [
      item("a", "Dentist", "2026-12-30T08:30:00+01:00"),
      item("b", "Lunch", "2026-12-30T12:00:00+01:00"),
      item("c", "Film", "2026-12-30T19:00:00+01:00"),
    ],
  };

  it("mini shows the three things the hub sends", async () => {
    fakeHub({ "/today": body(DATA) });
    await show("tomorrow-preview", "mini");
    expect(screen.getByText("08:30 Dentist")).toBeInTheDocument();
    expect(screen.getByText("12:00 Lunch")).toBeInTheDocument();
    expect(screen.getByText("19:00 Film")).toBeInTheDocument();
    expect(screen.queryByText(/more/)).toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is today's card", async (view) => {
    fakeHub({ "/today": body(DATA) });
    await show("tomorrow-preview", view);
    expect(screen.getByRole("heading", { name: "Tomorrow" })).toBeInTheDocument();
    expect(screen.getByText("Film")).toBeInTheDocument();
  });

  it.each(VIEWS)("%s is not relevant with nothing tomorrow", async (view) => {
    fakeHub();
    await show("tomorrow-preview", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("page buttons", () => {
  const catalog = [
    meta("page-buttons"),
    fake("secret", { private: true, area: null }),
    fake("open", { area: null }),
  ];
  const doc = docOf({ "c-diary": [place("secret")], "c-mixed": [place("secret"), place("open")], home: [place("secret")] });
  doc.pages = [
    { id: "home", label: "Today & home", button: true, custom: false },
    { id: "media", label: "Media", button: true, custom: false },
    { id: "c-diary", label: "Diary", button: true, custom: true },
    { id: "c-mixed", label: "Mixed", button: true, custom: true },
    { id: "c-empty", label: "Empty", button: true, custom: true },
    { id: "c-hidden", label: "Hidden", button: false, custom: true },
  ];
  const draw = (view: View) =>
    renderWith(
      catalog,
      <PageData needsToday={false}>
        <SectionHost meta={meta("page-buttons")} view={view} always={false} />
      </PageData>,
    );
  const names = () => within(document.querySelector('[data-slot="page-buttons"]') as HTMLElement).getAllByRole("link").map((a) => a.textContent);

  it.each(VIEWS)("%s lists the pages with a button in order", async (view) => {
    fakeHub({ "/ui/layout": hubDoc(doc) });
    await draw(view);
    expect(names().slice(0, 5)).toEqual(["Today & home", "Media", "Diary", "Mixed", "Empty"]);
    expect(screen.queryByRole("link", { name: "Hidden" })).toBeNull();
    expect(screen.getByRole("link", { name: "Diary" })).toHaveAttribute("href", "#/t/c-diary");
    expect(screen.getByRole("link", { name: "Media" })).toHaveAttribute("href", "#/media");
  });

  it("mini runs the links along one line", async () => {
    fakeHub({ "/ui/layout": hubDoc(doc) });
    await draw("mini");
    const lines = document.querySelectorAll(".mini-line");
    expect(lines).toHaveLength(1);
    expect(lines[0]?.textContent?.startsWith("Today & home · Media · Diary · Mixed · Empty")).toBe(true);
    expect(document.querySelector("ul")).toBeNull();
  });

  it.each(VIEWS)("%s leaves out all-private pages for guests", async (view) => {
    fakeHub({ "/ui/layout": hubDoc(doc), "/guest-mode": GUEST_ON });
    await draw(view);
    expect(names()).not.toContain("Diary");
    expect(names()).not.toContain("Today & home");
    expect(names()).toEqual(expect.arrayContaining(["Media", "Mixed", "Empty"]));
  });
});

const BADGES = [
  { id: "library", label: "Library", count: 3, stale: false, error: null, enabled: true },
  { id: "network", label: "Network", count: null, stale: true, error: null, enabled: true },
  { id: "notes", label: "Notes", count: 1, stale: false, error: "boom", enabled: true },
];
const EDITION = { available: true, date: "2026-12-29", title: "T", weekend: false, closing: "c", stories: [{}, {}] };

describe("sources", () => {
  it("mini names what needs a look and counts the news", async () => {
    fakeHub({ "/sources/badges": body(BADGES), "/edition": body(EDITION) });
    await show("sources", "mini");
    expect(screen.getByText("Needs a look: Network, Notes")).toBeInTheDocument();
    expect(screen.getByText("2 news stories")).toBeInTheDocument();
  });

  it("mini does not count zero stories", async () => {
    fakeHub({ "/sources/badges": body([BADGES[0]]), "/edition": body({ ...EDITION, stories: [] }) });
    await show("sources", "mini");
    expect(screen.queryByText(/news stor/)).toBeNull();
    expect(screen.getByText("All quiet")).toBeInTheDocument();
  });

  it("mini says when all is quiet", async () => {
    fakeHub({ "/sources/badges": body([BADGES[0]]), "/edition": body({}, 404) });
    await show("sources", "mini");
    expect(screen.getByText("All quiet")).toBeInTheDocument();
  });

  it.each(["medium", "full"] as const)("%s is today's row", async (view) => {
    fakeHub({ "/sources/badges": body(BADGES), "/edition": body(EDITION) });
    await show("sources", view);
    const nav = screen.getByRole("navigation", { name: "Sources" });
    expect(within(nav).getByRole("link", { name: /News 2/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Library 3/ })).toBeInTheDocument();
  });

  it.each(VIEWS)("%s is not relevant without sources or news", async (view) => {
    fakeHub({ "/sources/badges": body([]), "/edition": body({}, 404) });
    await show("sources", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("admin links", () => {
  it("mini links the admin pages and counts the inbox", async () => {
    const { setAdminToken } = await import("../../api/admin");
    setAdminToken("t");
    fakeHub({ "/admin/inbox/count": body({ count: 3 }) });
    await show("admin-links", "mini");
    expect(screen.getByRole("link", { name: "Admin" })).toHaveAttribute("href", "#/admin");
    expect(screen.getByRole("link", { name: "Inbox (3)" })).toHaveAttribute("href", "#/inbox");
    expect(screen.getByRole("link", { name: "Backlog" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Access" })).toBeInTheDocument();
    setAdminToken("");
  });

  it.each(["medium", "full"] as const)("%s is today's row with the wish button", async (view) => {
    fakeHub();
    await show("admin-links", view);
    const nav = screen.getByRole("navigation", { name: "Admin" });
    expect(within(nav).getByRole("button", { name: "I want this" })).toBeInTheDocument();
  });
});

describe.each(VIEWS)("wish add %s", (view) => {
  it("opens the form and stores a wish", async () => {
    const posted: string[] = [];
    fakeHub({
      "POST /cooling-off": (_url, init) => {
        posted.push(String(init?.body));
        return json({ id: 1, name: "Tent", price: 900, link: null, decide_on: "2027-01-28", due: false, outcome: null }, 201);
      },
    });
    await show("wish-add", view);
    await user().click(screen.getByRole("button", { name: "I want this" }));
    await user().type(screen.getByRole("textbox", { name: "What do you want?" }), "Tent");
    await user().type(screen.getByRole("spinbutton", { name: "Price in kr" }), "900");
    await user().click(screen.getByRole("button", { name: "Park it" }));
    await settle();
    expect(posted).toEqual(['{"name":"Tent","price":900}']);
    expect(screen.getByRole("button", { name: "I want this" })).toBeInTheDocument();
  });
});

const src = (available: boolean, stale = false) => ({ available, stale, as_of: "2026-12-29T08:00:00Z" });

describe.each(VIEWS)("source notes %s", (view) => {
  it("says which feeds are old or missing", async () => {
    fakeHub({ "/today": body({ ...today(), sources: { gcal: src(false), todoist: src(true, true), weather: src(true) } }) });
    await show("source-notes", view);
    expect(screen.getByText("Calendar: no data yet")).toBeInTheDocument();
    expect(screen.getByText(/^Tasks: .* old$/)).toBeInTheDocument();
  });

  it("is not relevant when the feeds are fresh", async () => {
    fakeHub({ "/today": body({ ...today(), sources: { gcal: src(true), todoist: src(true), weather: src(true) } }) });
    await show("source-notes", view, true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });
});

describe("fresh start in a preview", () => {
  const preview = { offer: { id: null, kind: "goal", name: "Run", message: "Restart 'Run' at half the old target?" } };

  it("asks without storing the offer, and still shows it", async () => {
    const hub = fakeHub({ "/fresh-start": body(preview) });
    await renderWith(
      frontCatalog,
      <PreviewContext.Provider value>
        <PageData needsToday={false}>
          <SectionHost meta={meta("fresh-start")} view="medium" always={false} />
        </PageData>
      </PreviewContext.Provider>,
    );
    expect(screen.getByText("Restart 'Run' at half the old target?")).toBeInTheDocument();
    const asked = hub.mock.calls.map(([url]) => url).filter((url) => url.startsWith("/fresh-start"));
    expect(asked).toEqual(["/fresh-start?preview=true"]);
  });

  it("stores it as before outside a preview", async () => {
    const hub = fakeHub({ "/fresh-start": body(OFFER) });
    await show("fresh-start", "medium");
    expect(hub.mock.calls.map(([url]) => url).filter((url) => url.startsWith("/fresh-start"))).toEqual(["/fresh-start"]);
  });
});

describe("page buttons and the Person page", () => {
  it("does not draw a saved button that could only lead home", async () => {
    const doc = docOf({});
    doc.pages = [
      { id: "home", label: "Today & home", button: true, custom: false },
      { id: "person", label: "Person", button: true, custom: false },
    ];
    fakeHub({ "/ui/layout": hubDoc(doc) });
    await show("page-buttons", "medium");
    expect(screen.getByRole("link", { name: "Today & home" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Person" })).toBeNull();
  });
});
