import { screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "meals")!;
const NOW = new Date(2026, 11, 29, 12, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const dinner = (name: string) => ({ date: "2026-12-29", name, recipe_id: 1 });
const hub = (today: unknown, tomorrow: unknown) => ({ "/meals/today": () => json({ today, tomorrow }) });

describe("meals section", () => {
  it("mini names tonight and tomorrow", async () => {
    await show(meta, "mini", hub(dinner("Pancakes"), dinner("Soup")));
    expect(screen.getByRole("heading", { name: "Dinner" })).toBeInTheDocument();
    expect(lines()).toEqual(["Today: Pancakes", "Tomorrow: Soup"]);
    expect(openLink()).not.toBeNull();
  });

  it("mini with only tomorrow", async () => {
    await show(meta, "mini", hub(null, dinner("Soup")));
    expect(lines()).toEqual(["Tomorrow: Soup"]);
  });

  it.each(["medium", "full"] as const)("%s is the dinner line", async (view) => {
    await show(meta, view, hub(dinner("Pancakes"), dinner("Soup")));
    expect(screen.getByRole("link", { name: "Dinner: Pancakes" })).toHaveAttribute("href", "#/meals");
    expect(screen.getByRole("region", { name: "Dinner" })).toHaveTextContent("· tomorrow: Soup");
  });

  it("is not relevant without a dinner", async () => {
    await show(meta, "full", hub(null, null));
    expect(document.querySelector('[data-slot="meals"]')).toBeNull();
  });
});
