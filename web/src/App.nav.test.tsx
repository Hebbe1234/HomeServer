import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { DayItem, Today } from "./api/today";
import App from "./App";
import { loadSections } from "./sections/loadSections";

const FRESH = { available: true, as_of: "2026-11-23T11:00:00Z", stale: false };
const SOURCES = { weather: FRESH, todoist: FRESH, gcal: FRESH };

function task(id: string, title: string): DayItem {
  return {
    kind: "task",
    id,
    title,
    group: "anytime",
    start: "2026-11-23",
    end: null,
    priority: 3,
    state: null,
  };
}
function day(date: string, items: DayItem[]): Today {
  return {
    date,
    in_window: true,
    items,
    tomorrow_preview: [],
    weather: null,
    sources: SOURCES,
  };
}

let requested: string[];
let posts: string[];
let completeStatus: number;
let todayItems: DayItem[];
let holdDates = false;

beforeAll(loadSections, 60_000);
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 23, 12, 0, 0));
  requested = [];
  posts = [];
  completeStatus = 200;
  holdDates = false;
  todayItems = [task("t1", "Call mum"), task("t2", "Pay bill")];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        posts.push(url);
        if (completeStatus === 200)
          todayItems = todayItems.filter((i) => !url.includes(`/${i.id}/`));
        return new Response("{}", { status: completeStatus });
      }
      requested.push(url);
      if (url === "/guest-mode") return new Response(JSON.stringify({ active: false, reason: null, until: null }));
      if (url.startsWith("/weather/current"))
        return new Response(
          JSON.stringify({ temperature_c: 7.2, wind_kmh: 14, weather_code: 3, as_of: "2026-11-23T11:55:00Z", stale: false }),
        );
      if (url.startsWith("/prices"))
        return new Response(
          JSON.stringify({
            hours: [{ start: "2026-11-23T12:00:00+01:00", dkk_per_kwh: 1.234 }],
            current: { start: "2026-11-23T12:00:00+01:00", dkk_per_kwh: 1.234 },
            window_hours: 3,
            cheapest_window: null,
            as_of: "2026-11-23T11:55:00Z",
            stale: false,
          }),
        );
      const date = new URL(url, "http://x").searchParams.get("date");
      if (date && holdDates) return new Promise<Response>(() => {}); // the new day is still loading
      if (!date)
        return new Response(JSON.stringify(day("2026-11-23", todayItems)));
      return new Response(
        JSON.stringify(
          day(date, [{ ...task("x" + date, "Item on " + date), start: date }]),
        ),
      );
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function loaded(text = "Call mum") {
  render(<App />);
  await screen.findByText(text);
}

describe("day navigation", () => {
  it("has previous disabled on today and moves forward with the next button", async () => {
    await loaded();
    expect(screen.getByRole("button", { name: "Previous day" })).toBeDisabled();
    await userEvent
      .setup({ advanceTimers: vi.advanceTimersByTime })
      .click(screen.getByRole("button", { name: "Next day" }));
    expect(await screen.findByText("Item on 2026-11-24")).toBeInTheDocument();
    expect(requested.filter((u) => u.startsWith("/today")).at(-1)).toBe("/today?date=2026-11-24");
    expect(screen.getByRole("button", { name: "Previous day" })).toBeEnabled();
  });

  it("goes back to today (no date parameter) and stops after +13 days", async () => {
    await loaded();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole("button", { name: "Next day" }));
    await screen.findByText("Item on 2026-11-24");
    await user.click(screen.getByRole("button", { name: "Previous day" }));
    expect(await screen.findByText("Call mum")).toBeInTheDocument();
    for (let n = 1; n <= 13; n++)
      await user.click(screen.getByRole("button", { name: "Next day" }));
    expect(await screen.findByText("Item on 2026-12-06")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next day" })).toBeDisabled();
  });

  it("works with the arrow keys", async () => {
    await loaded();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    expect(await screen.findByText("Item on 2026-11-24")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "ArrowLeft" });
    expect(await screen.findByText("Call mum")).toBeInTheDocument();
  });

  it("changes day on a horizontal swipe, not on a vertical scroll or a small drag", async () => {
    await loaded();
    const plan = screen.getByRole("region", { name: "Day plan" });
    const drag = (dx: number, dy: number) => {
      fireEvent.pointerDown(plan, {
        pointerId: 1,
        clientX: 300,
        clientY: 300,
        pointerType: "touch",
      });
      fireEvent.pointerUp(plan, {
        pointerId: 1,
        clientX: 300 + dx,
        clientY: 300 + dy,
        pointerType: "touch",
      });
    };
    drag(-20, 0);
    drag(-10, 200);
    expect(requested.filter((u) => u.includes("date="))).toHaveLength(0);
    drag(-120, 10); // swipe left: the next day
    expect(await screen.findByText("Item on 2026-11-24")).toBeInTheDocument();
    drag(120, 10); // swipe right: back
    expect(await screen.findByText("Call mum")).toBeInTheDocument();
  });

  it("keeps today's weather in the sidebar on every day", async () => {
    await loaded();
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(await within(side).findByText("7°")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    await screen.findByText("Item on 2026-11-24");
    expect(within(side).getByText("7°")).toBeInTheDocument();
  });

  it("does not blink the sidebar while the next day is loading", async () => {
    await loaded();
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    await within(side).findByText("7°");
    holdDates = true;
    fireEvent.keyDown(document, { key: "ArrowRight" });
    // Straight away, with the new day still pending: nothing in the sidebar may disappear.
    expect(within(side).getByText("7°")).toBeInTheDocument();
    expect(within(side).getByText("23")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "ArrowLeft" });
    expect(within(side).getByText("7°")).toBeInTheDocument();
    expect(within(side).getByText("23")).toBeInTheDocument();
  });

  it("keeps today's date next to the clock while the list shows another day", async () => {
    await loaded();
    fireEvent.keyDown(document, { key: "ArrowRight" });
    await screen.findByText("Item on 2026-11-24");
    const side = screen.getByRole("complementary", {
      name: "Date and weather",
    });
    expect(within(side).getByText("23")).toBeInTheDocument();
    expect(within(side).queryByText("24")).toBeNull();
    expect(screen.getByText("Tomorrow")).toBeInTheDocument(); // the list's own header
  });
});

describe("item details", () => {
  it("opens on tap and closes with the button or Escape", async () => {
    await loaded();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole("button", { name: /Details: Call mum/ }));
    const dialog = screen.getByRole("dialog", { name: "Call mum" });
    expect(within(dialog).getByText("Task")).toBeInTheDocument();
    expect(within(dialog).getByText("High priority")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.click(screen.getByRole("button", { name: /Details: Call mum/ }));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("tap to complete", () => {
  it("removes the task at once and posts to the hub", async () => {
    await loaded();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole("button", { name: "Complete Call mum" }));
    await waitFor(() => expect(posts).toEqual(["/tasks/t1/complete"]));
    await waitFor(() => expect(screen.queryByText("Call mum")).toBeNull());
    expect(screen.getByText("Pay bill")).toBeInTheDocument();
  });

  it("brings the task back and shows an error when the hub fails", async () => {
    completeStatus = 502;
    await loaded();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole("button", { name: "Complete Call mum" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not complete “Call mum”",
    );
    expect(screen.getByText("Call mum")).toBeInTheDocument();
  });

  it("treats 404 as already done: the task just goes away", async () => {
    completeStatus = 404;
    await loaded();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.click(screen.getByRole("button", { name: "Complete Call mum" }));
    await waitFor(() => expect(screen.queryByText("Call mum")).toBeNull());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no complete button on events", async () => {
    todayItems = [
      {
        kind: "event",
        id: "e1",
        title: "Dinner",
        group: "all_day",
        start: "2026-11-23",
        end: null,
        priority: null,
        state: null,
      },
    ];
    await loaded("Dinner");
    expect(screen.queryByRole("button", { name: /Complete/ })).toBeNull();
  });
});
