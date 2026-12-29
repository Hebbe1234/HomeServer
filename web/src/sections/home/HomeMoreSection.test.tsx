import { screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { homeCatalog } from "./catalog";
import { openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "home-more")!;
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

describe("home more section", () => {
  it.each(["mini", "medium", "full"] as const)("%s links the meal plan and the shipped log", async (view) => {
    await show(meta, view);
    const nav = screen.getByRole("navigation", { name: "More on this page" });
    expect(Array.from(nav.querySelectorAll("a"), (a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Meal plan", "#/meals"],
      ["Shipped log", "#/shipped"],
    ]);
    expect(openLink()).toBeNull();
  });
});
