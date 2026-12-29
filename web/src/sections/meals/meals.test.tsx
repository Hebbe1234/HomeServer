import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { showSections } from "../showSections";
import { calls, docOf, fakeHub, hubDoc, json, place, renderWith, settle } from "../testHub";
import { mealsCatalog } from "./catalog";
import { MealsRoom } from "./MealsRoom";

const RECIPE = { id: 1, name: "Pancakes", servings: 4, notes: "", ingredients: [{ name: "milk", qty: 2, unit: "l" }, { name: "egg", qty: 3, unit: "" }] };
let plan: unknown[];
let grocery: { name: string; qty: number; unit: string; text: string }[];
let pushStatus: number;
let hub: ReturnType<typeof fakeHub>;
const IDS = ["meals-week", "meals-grocery"];

function handlers(extra: Parameters<typeof fakeHub>[0] = {}) {
  return {
    "/meals/plan": () => json(plan),
    "/meals/recipes": () => json([RECIPE]),
    "/meals/grocery": (url: string) => json({ week: url.split("=")[1], items: grocery }),
    "POST /meals/grocery/push": () => json({ week: "2026-W51", created: 2, skipped: 1 }, pushStatus),
    ...extra,
  };
}

async function load(run: Promise<unknown>) {
  await run;
  for (let i = 0; i < 4; i++) await settle();
}

async function page(extra: Parameters<typeof fakeHub>[0] = {}) {
  const doc = docOf({ meals: IDS.map((id) => place(id)) });
  doc.pages.push({ id: "meals", label: "Meals", button: false, custom: false });
  hub = fakeHub(handlers({ "/ui/layout": hubDoc(doc), ...extra }));
  await load(renderWith(mealsCatalog, <MealsRoom />));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 11, 15, 12, 0, 0)); // Tuesday of week 51
  plan = [
    { date: "2026-12-14", recipe_id: 1, free_text: null },
    { date: "2026-12-16", recipe_id: null, free_text: "Takeaway" },
  ];
  grocery = [
    { name: "egg", qty: 3, unit: "", text: "egg 3" },
    { name: "milk", qty: 2, unit: "l", text: "milk 2 l" },
  ];
  pushStatus = 200;
  hub = fakeHub(handlers());
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the meal plan page", () => {
  it("shows the week, highlights today, expands a recipe and lists the groceries", async () => {
    await page();
    expect(screen.getByRole("heading", { name: "Meal plan" })).toBeInTheDocument();
    expect(document.querySelectorAll(".meals-day")).toHaveLength(7);
    expect(screen.getByText("Takeaway")).toBeInTheDocument();
    expect(document.querySelector('[data-today="true"] .meals-weekday')?.textContent).toBe("Tue");
    fireEvent.click(screen.getByRole("button", { name: "Pancakes" }));
    expect(screen.getByRole("list", { name: "Ingredients of Pancakes" })).toHaveTextContent("milk 2 l");
    expect(screen.getByRole("region", { name: "Grocery list" })).toHaveTextContent("egg 3");
    expect(calls(hub, "/meals/plan")).toBeLessThanOrEqual(2);
  });

  it("says an empty week is empty, and draws no sections", async () => {
    plan = [];
    await page();
    expect(screen.getByText("Nothing planned this week. Ask Claude to plan the week.")).toBeInTheDocument();
    expect(document.querySelector(".slot")).toBeNull();
  });

  it("says when the hub cannot be reached", async () => {
    await page({ "/meals/plan": () => json({}, 500) });
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Meal plan");
  });

  it("moves on to the next week after Sunday", async () => {
    vi.setSystemTime(new Date(2026, 11, 20, 23, 59, 30)); // Sunday
    await page();
    expect(document.querySelector('[data-today="true"] .meals-weekday')?.textContent).toBe("Sun");
    plan = [{ date: "2026-12-21", recipe_id: null, free_text: "Soup" }];
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByText("Soup")).toBeInTheDocument();
    expect(document.querySelector('[data-today="true"] .meals-weekday')?.textContent).toBe("Mon");
    expect(hub.mock.calls.some(([url]) => url === "/meals/grocery?week=2026-W52")).toBe(true);
  });
});

describe("a new week that cannot be fetched", () => {
  it("says so and tries again after a minute", async () => {
    vi.setSystemTime(new Date(2026, 11, 20, 23, 59, 30)); // Sunday
    let down = false;
    await page({ "/meals/plan": () => (down ? json({}, 500) : json(plan)) });
    down = true;
    const wait = async (ms: number) => {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });
      for (let i = 0; i < 4; i++) await settle();
    };
    await wait(40_000);
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Meal plan");
    expect(document.querySelector(".slot")).toBeNull();
    down = false;
    plan = [{ date: "2026-12-21", recipe_id: null, free_text: "Soup" }];
    await wait(61_000);
    expect(screen.getByText("Soup")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("send to Todoist", () => {
  it("forgets a finished or failed result once every copy has left", async () => {
    for (const status of [200, 502]) {
      pushStatus = status;
      const first = await showSections(mealsCatalog, ["meals-grocery"]);
      for (let i = 0; i < 4; i++) await settle();
      fireEvent.click(screen.getByRole("button", { name: "Send to Todoist" }));
      for (let i = 0; i < 4; i++) await settle();
      first.unmount();
      const second = await showSections(mealsCatalog, ["meals-grocery"]);
      for (let i = 0; i < 4; i++) await settle();
      expect(screen.queryByRole("status")).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
      second.unmount();
    }
  });

  it("keeps a running send blocked, and drops its result if nobody waited for it", async () => {
    const answer: ((r: Response) => void)[] = [];
    hub = fakeHub(handlers({ "POST /meals/grocery/push": () => new Promise<Response>((resolve) => answer.push(resolve)) }));
    const draw = async () => {
      const result = await showSections(mealsCatalog, ["meals-grocery"]);
      for (let i = 0; i < 4; i++) await settle();
      return result;
    };
    const first = await draw();
    fireEvent.click(screen.getByRole("button", { name: "Send to Todoist" }));
    first.unmount();
    const second = await draw();
    expect(screen.getByRole("button", { name: "Sending…" })).toBeDisabled();
    second.unmount();
    await act(async () => answer[0]?.(json({ week: "2026-W51", created: 2, skipped: 0 })));
    await draw();
    expect(screen.getByRole("button", { name: "Send to Todoist" })).toBeEnabled();
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("send to Todoist in copies", () => {
  it("shows the result in every copy", async () => {
    await load(showSections(mealsCatalog, ["meals-grocery", "meals-grocery"]));
    fireEvent.click(screen.getAllByRole("button", { name: "Send to Todoist" })[0]!);
    for (const button of screen.getAllByRole("button")) expect(button).toHaveTextContent("Sending…");
    for (let i = 0; i < 4; i++) await settle();
    const statuses = screen.getAllByRole("status");
    expect(statuses).toHaveLength(2);
    for (const s of statuses) expect(s).toHaveTextContent("Sent 2 to Todoist, 1 were already there");
    expect(calls(hub, "/meals/grocery/push")).toBe(1);
  });

  it("shows a failure", async () => {
    pushStatus = 502;
    await load(showSections(mealsCatalog, ["meals-grocery"]));
    fireEvent.click(screen.getByRole("button", { name: "Send to Todoist" }));
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not send to Todoist. Try again.");
  });
});

describe("meal minis and mediums", () => {
  it("says the week and the list in three lines at most", async () => {
    await load(showSections(mealsCatalog, IDS, { view: "mini" }));
    const week = screen.getByRole("region", { name: "This week's meals" });
    expect(week).toHaveTextContent("2 of 7 dinners planned");
    expect(week).toHaveTextContent("Today: nothing planned");
    expect(week).toHaveTextContent("Next: Wed, Takeaway");
    const list = screen.getByRole("region", { name: "Grocery list" });
    expect(list).toHaveTextContent("2 items to buy");
    expect(list).toHaveTextContent("egg 3, milk 2 l");
    for (const r of [week, list]) expect(r.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
  });

  it("uses one for one", async () => {
    plan = [{ date: "2026-12-15", recipe_id: 1, free_text: null }];
    grocery = [grocery[0]!];
    await load(showSections(mealsCatalog, IDS, { view: "mini" }));
    expect(screen.getByText("1 of 7 dinners planned")).toBeInTheDocument();
    expect(screen.getByText("Today: Pancakes")).toBeInTheDocument();
    expect(screen.getByText("1 item to buy")).toBeInTheDocument();
  });

  it("is short in medium with links to the whole", async () => {
    grocery = Array.from({ length: 11 }, (_, i) => ({ name: `i${i}`, qty: 1, unit: "", text: `item ${i}` }));
    await load(showSections(mealsCatalog, IDS, { view: "medium" }));
    const week = screen.getByRole("region", { name: "Meal plan" });
    expect(within(week).getAllByRole("listitem")).toHaveLength(3);
    expect(within(week).getByRole("link", { name: "Whole week" })).toHaveAttribute("href", "#/meals");
    const list = screen.getByRole("region", { name: "Grocery list" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(8);
    expect(within(list).getByRole("link", { name: "+3 more" })).toHaveAttribute("href", "#/meals");
    expect(within(list).getByRole("button", { name: "Send to Todoist" })).toBeInTheDocument();
  });

  it("draws nothing for an empty week, or a word with Always show", async () => {
    plan = [];
    await load(showSections(mealsCatalog, IDS, { always: true }));
    expect(screen.getAllByText("Nothing right now")).toHaveLength(2);
  });
});
