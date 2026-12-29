import { screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "detour")!;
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

const detours = [
  { place: "Netto", tasks: ["Batteries", "Milk", "Stamps"], extra_minutes: 3.2, stop: ["Netto"] },
  { place: "Bauhaus", tasks: ["Screws"], extra_minutes: 9, stop: ["Bauhaus"] },
];
const hub = (body: unknown) => ({ "/detour": () => json(body) });

describe("detour section", () => {
  it("mini names the stop, the cost and the errands", async () => {
    await show(meta, "mini", hub(detours));
    expect(screen.getByRole("heading", { name: "Detour" })).toBeInTheDocument();
    expect(lines()).toEqual(["Netto: +3 min, 3 errands", "Batteries, Milk +1 more"]);
    expect(openLink()).not.toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is the detour line", async (view) => {
    await show(meta, view, hub(detours));
    expect(screen.getByText("Netto: +3 min on today's drive home, 3 errands in one stop")).toBeInTheDocument();
  });

  it("is not relevant without a detour", async () => {
    await show(meta, "full", hub([]));
    expect(document.querySelector('[data-slot="detour"]')).toBeNull();
    expect(meta.private).toBe(true);
  });
});
