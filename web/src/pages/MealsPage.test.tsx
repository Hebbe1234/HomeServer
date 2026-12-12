import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DinnerLine } from "../components/DinnerLine";
import { weekOf } from "../api/meals";
import MealsPage from "./MealsPage";

const RECIPE = { id: 1, name: "Pancakes", servings: 4, notes: "", ingredients: [{ name: "milk", qty: 2, unit: "l" }, { name: "egg", qty: 3, unit: "" }] };
const PLAN = [
  { date: "2026-12-14", recipe_id: 1, free_text: null },
  { date: "2026-12-16", recipe_id: null, free_text: "Takeaway" },
];
const GROCERY = { week: "2026-W51", items: [{ name: "egg", qty: 3, unit: "", text: "egg 3" }, { name: "milk", qty: 2, unit: "l", text: "milk 2 l" }] };

let pushStatus = 200;
function stub(plan: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.startsWith("/meals/plan")) return new Response(JSON.stringify(plan));
      if (url === "/meals/recipes") return new Response(JSON.stringify([RECIPE]));
      if (url.startsWith("/meals/grocery/push") && init?.method === "POST")
        return new Response(JSON.stringify({ week: "2026-W51", created: 2, skipped: 0 }), { status: pushStatus });
      if (url.startsWith("/meals/grocery")) return new Response(JSON.stringify(GROCERY));
      return new Response("{}", { status: 404 });
    }),
  );
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 15, 12, 0, 0)); // Tuesday of week 51
  pushStatus = 200;
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("weekOf", () => {
  it("gives the ISO week and its seven dates", () => {
    const w = weekOf(new Date(2026, 11, 15));
    expect(w.week).toBe("2026-W51");
    expect(w.days[0]).toBe("2026-12-14");
    expect(w.days[6]).toBe("2026-12-20");
    expect(weekOf(new Date(2027, 0, 1)).week).toBe("2026-W53");
  });
});

describe("MealsPage", () => {
  it("shows the week, highlights today and expands a recipe", async () => {
    stub(PLAN);
    render(<MealsPage />);
    const recipe = await screen.findByRole("button", { name: "Pancakes" });
    expect(screen.getByText("Takeaway")).toBeInTheDocument();
    expect(document.querySelector('[data-today="true"] .meals-weekday')?.textContent).toBe("Tue");
    expect(screen.queryByText(/milk 2 l/, { selector: ".meals-ingredients li" })).toBeNull();
    fireEvent.click(recipe);
    expect(screen.getByRole("list", { name: "Ingredients of Pancakes" })).toHaveTextContent("milk 2 l");
    expect(screen.getByRole("region", { name: "Grocery list" })).toHaveTextContent("egg 3");
  });

  it("sends the list to Todoist and shows the result", async () => {
    stub(PLAN);
    render(<MealsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Send to Todoist" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Sent 2 to Todoist");
  });

  it("shows a failure when the push fails", async () => {
    stub(PLAN);
    pushStatus = 502;
    render(<MealsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Send to Todoist" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not send to Todoist");
  });

  it("shows a friendly hint for an empty week", async () => {
    stub([]);
    render(<MealsPage />);
    expect(await screen.findByText(/Ask Claude to plan the week/)).toBeInTheDocument();
  });
});

describe("DinnerLine", () => {
  it("is absent without a plan", () => {
    const { container } = render(<DinnerLine meals={null} />);
    expect(container).toBeEmptyDOMElement();
    const { container: c2 } = render(<DinnerLine meals={{ today: null, tomorrow: null }} />);
    expect(c2).toBeEmptyDOMElement();
  });

  it("shows tonight's dinner and links to the page", () => {
    render(<DinnerLine meals={{ today: { date: "2026-12-15", name: "Pancakes", recipe_id: 1 }, tomorrow: null }} />);
    expect(screen.getByRole("link", { name: "Dinner: Pancakes" })).toHaveAttribute("href", "#/meals");
  });

  it("falls back to tomorrow", () => {
    render(<DinnerLine meals={{ today: null, tomorrow: { date: "2026-12-16", name: "Soup", recipe_id: null } }} />);
    expect(screen.getByRole("link", { name: "Dinner tomorrow: Soup" })).toBeInTheDocument();
  });
});

