import { screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "pocket")!;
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

const pocket = (extra = {}) => ({
  items: [
    { kind: "weather", text: "Umbrella", reason: "0.4 mm of rain at 15:00" },
    { kind: "errand", text: "Batteries", reason: "errand task" },
    { kind: "gift", text: "Book", reason: "Ada has a birthday today" },
    { kind: "always", text: "Keys", reason: "always carry" },
  ],
  leave_by: new Date(NOW.getTime() + 3_600_000).toISOString(),
  show_from: new Date(NOW.getTime() - 3_600_000).toISOString(),
  return_time: new Date(NOW.getTime() + 8 * 3_600_000).toISOString(),
  leave_by_source: "presence",
  return_time_source: "calendar",
  ...extra,
});
const hub = (body: unknown = pocket()) => ({ "/pocket": () => json(body) });

describe("pocket section", () => {
  it("mini names what to take and when to leave", async () => {
    await show(meta, "mini", hub());
    expect(screen.getByRole("heading", { name: "Take with you" })).toBeInTheDocument();
    expect(lines()).toEqual(["Umbrella, Batteries, Book +1 more", "Leave by 13:00"]);
    expect(openLink()).toHaveAttribute("href", "#/x/pocket");
  });

  it("mini cuts long titles", async () => {
    const items = [
      { kind: "return", text: "Return The Hitchhiker's Guide to the Galaxy, the complete radio series", reason: "due today" },
    ];
    await show(meta, "mini", hub(pocket({ items })));
    expect(lines()[0]).toBe("Return The Hitchhiker's…");
  });

  it.each(["medium", "full"] as const)("%s is the card with reasons", async (view) => {
    await show(meta, view, hub());
    expect(screen.getByRole("region", { name: "Take with you" })).toBeInTheDocument();
    expect(screen.getByText("Umbrella")).toBeInTheDocument();
    expect(screen.getByText("0.4 mm of rain at 15:00")).toBeInTheDocument();
    expect(screen.getByText("Keys")).toBeInTheDocument();
  });

  it("is not relevant once it is time to have left", async () => {
    await show(meta, "full", hub(pocket({ leave_by: new Date(NOW.getTime() - 60_000).toISOString() })));
    expect(document.querySelector('[data-slot="pocket"]')).toBeNull();
    expect(meta.private).toBe(true);
  });
});
