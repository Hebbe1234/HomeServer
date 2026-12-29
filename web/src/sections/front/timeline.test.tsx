import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DayItem, Today } from "../../api/today";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, json, renderWith, settle } from "../testHub";
import { frontCatalog } from "./catalog";
import { body, meta, preload, show } from "./testFront";

preload();

const FRESH = { available: true, as_of: "2026-12-29T09:00:00Z", stale: false };
const SOURCES = { weather: FRESH, todoist: FRESH, gcal: FRESH };

function event(id: string, title: string, from: string, to: string): DayItem {
  return { kind: "event", id, title, group: "timed", start: `2026-12-29T${from}:00`, end: `2026-12-29T${to}:00`, priority: null, state: null };
}
function task(id: string, title: string): DayItem {
  return { kind: "task", id, title, group: "anytime", start: "2026-12-29", end: null, priority: 3, state: null };
}
function day(date: string, items: DayItem[], extra: Partial<Today> = {}): Today {
  return { date, in_window: true, items, tomorrow_preview: [], weather: null, sources: SOURCES, ...extra };
}

let items: DayItem[];
let requested: string[];

function hub(overrides: Parameters<typeof fakeHub>[0] = {}) {
  return fakeHub({
    "/today": (url) => {
      requested.push(url);
      const date = new URL(url, "http://x").searchParams.get("date");
      return json(date ? day(date, [{ ...task("x", "Item on " + date), start: date }]) : day("2026-12-29", items));
    },
    "POST /tasks/t1/complete": () => {
      items = items.filter((i) => i.id !== "t1");
      return json({});
    },
    ...overrides,
  });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 29, 12, 0, 0));
  window.localStorage.clear();
  requested = [];
  items = [event("e0", "Breakfast", "08:00", "09:00"), event("e1", "Lunch", "12:30", "13:00"), event("e2", "Review", "15:00", "16:00"), task("t1", "Call mum"), task("t2", "Pay bill")];
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
const press = async (key: string, target: Element | Document = document) => {
  fireEvent.keyDown(target, { key });
  await settle();
};

describe("timeline mini", () => {
  it("shows the next things left today and the count of the rest", async () => {
    hub();
    await show("timeline", "mini");
    expect(screen.getByText("12:30 Lunch")).toBeInTheDocument();
    expect(screen.getByText("15:00 Review")).toBeInTheDocument();
    expect(screen.getByText("+2 more")).toBeInTheDocument();
    expect(screen.queryByText(/Breakfast/)).toBeNull();
  });

  it("says when nothing is left", async () => {
    items = [event("e0", "Breakfast", "08:00", "09:00")];
    hub();
    await show("timeline", "mini");
    expect(screen.getByText("Nothing more today")).toBeInTheDocument();
  });

  it("shows guests the coming events only", async () => {
    items = [event("e1", "Lunch", "12:30", "13:00"), event("e3", "Doctor privat", "14:00", "15:00"), task("t1", "Call mum")];
    hub({ "/guest-mode": body({ active: true, reason: "manual", until: null }) });
    await show("timeline", "mini");
    expect(screen.getByText("12:30 Lunch")).toBeInTheDocument();
    expect(screen.queryByText(/Doctor|Call mum/)).toBeNull();
  });

  it("ignores the arrow keys", async () => {
    hub();
    await show("timeline", "mini");
    await press("ArrowRight");
    expect(requested.filter((u) => u.includes("date="))).toEqual([]);
  });

  it("keeps today's list while another copy shows another day", async () => {
    hub();
    await renderWith(
      frontCatalog,
      <PageData needsToday>
        <SectionHost meta={meta("timeline")} view="mini" always={false} />
        <SectionHost meta={meta("timeline")} view="medium" always={false} />
      </PageData>,
    );
    await press("ArrowRight");
    expect(screen.getByText("Item on 2026-12-30")).toBeInTheDocument();
    expect(screen.getByText("12:30 Lunch")).toBeInTheDocument();
  });

  it.each(["mini", "medium", "full"] as const)("%s is not there before the hub has answered", async (view) => {
    hub({ "/today": () => json({}, 500) });
    await show("timeline", view, true);
    expect(screen.getByText("No data yet")).toBeInTheDocument();
  });
});

describe.each(["medium", "full"] as const)("timeline %s", (view) => {
  it("lists the day with its navigation", async () => {
    hub();
    await show("timeline", view);
    expect(screen.getByText("Call mum")).toBeInTheDocument();
    expect(screen.getByText("Breakfast")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous day" })).toBeDisabled();
    expect(screen.getByText("Tue 29 Dec · 12:00")).toBeInTheDocument();
  });

  it("changes day with the buttons and the arrow keys, and keeps the frame while loading", async () => {
    hub();
    await show("timeline", view);
    await user().click(screen.getByRole("button", { name: "Next day" }));
    await settle();
    expect(screen.getByText("Item on 2026-12-30")).toBeInTheDocument();
    await press("ArrowLeft");
    expect(screen.getByText("Call mum")).toBeInTheDocument();
  });

  it("does not take arrow keys while typing", async () => {
    hub();
    await show("timeline", view);
    const field = document.createElement("input");
    document.body.appendChild(field);
    await press("ArrowRight", field);
    field.remove();
    expect(screen.getByText("Call mum")).toBeInTheDocument();
    expect(requested.filter((u) => u.includes("date="))).toEqual([]);
  });

  it("changes day on a horizontal swipe only", async () => {
    hub();
    await show("timeline", view);
    const area = screen.getByRole("region", { name: "Day plan" });
    const drag = async (dx: number, dy: number) => {
      fireEvent.pointerDown(area, { clientX: 300, clientY: 300 });
      fireEvent.pointerUp(area, { clientX: 300 + dx, clientY: 300 + dy });
      await settle();
    };
    await drag(-20, 0);
    await drag(-10, 200);
    expect(requested.filter((u) => u.includes("date="))).toEqual([]);
    await drag(-120, 10);
    expect(screen.getByText("Item on 2026-12-30")).toBeInTheDocument();
    await drag(120, 10);
    expect(screen.getByText("Call mum")).toBeInTheDocument();
  });

  it("completes a task and says when that fails", async () => {
    hub({ "POST /tasks/t2/complete": () => json({}, 500) });
    await show("timeline", view);
    await user().click(screen.getByRole("button", { name: "Complete Call mum" }));
    await settle();
    expect(screen.queryByText("Call mum")).toBeNull();
    await user().click(screen.getByRole("button", { name: "Complete Pay bill" }));
    await settle();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not complete “Pay bill”. Try again.");
    expect(screen.getByText("Pay bill")).toBeInTheDocument();
  });

  it("opens and closes item details, outside the swipe area", async () => {
    hub();
    await show("timeline", view);
    await user().click(screen.getByRole("button", { name: "Details: Call mum" }));
    const dialog = screen.getByRole("dialog", { name: "Call mum" });
    expect(screen.getByRole("region", { name: "Day plan" })).not.toContainElement(dialog);
    await user().click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says when nothing is planned, and when there is no data for the day", async () => {
    hub({ "/today": (url) => json(url.includes("date=") ? day("2026-12-30", [], { in_window: false }) : day("2026-12-29", [])) });
    await show("timeline", view);
    expect(screen.getByText("Nothing planned")).toBeInTheDocument();
    await press("ArrowRight");
    expect(screen.getByText("No data for this day")).toBeInTheDocument();
  });

  it("shows guests the calm face", async () => {
    hub({ "/guest-mode": body({ active: true, reason: "manual", until: null }) });
    await show("timeline", view);
    expect(screen.getByRole("region", { name: "Today's plan" })).toHaveTextContent("Lunch");
    expect(screen.queryByText("Call mum")).toBeNull();
  });
});
