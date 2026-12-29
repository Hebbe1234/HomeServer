import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json, settle } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "stockpile")!;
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

const offer = {
  offer: {
    text: "A rainy week: add 3 films (12 GB)?",
    total_gb: 12.4,
    films: ["Heat", "Dune", "Alien"].map((title, i) => ({ tmdb_id: i, title, size_gb: 4 })),
  },
  added: [],
};
const added = { offer: null, added: [{ id: 1, title: "Heat" }, { id: 2, title: "Dune" }] };
const hub = (body: unknown) => ({ "/stockpile": () => json(body) });

describe("stockpile section", () => {
  it("mini counts the offered films and names them", async () => {
    await show(meta, "mini", hub(offer));
    expect(screen.getByRole("heading", { name: "Stockpile" })).toBeInTheDocument();
    expect(lines()).toEqual(["3 films offered, 12 GB", "Heat, Dune +1 more"]);
    expect(screen.queryByRole("button")).toBeNull();
    expect(openLink()).not.toBeNull();
  });

  it("mini says what was added", async () => {
    await show(meta, "mini", hub(added));
    expect(lines()).toEqual(["Added to the shelf", "Heat, Dune"]);
  });

  it.each(["medium", "full"] as const)("%s offers to add", async (view) => {
    const { fetched } = await show(meta, view, { ...hub(offer), "POST /stockpile/add": () => json({}) });
    expect(screen.getByText("A rainy week: add 3 films (12 GB)?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await settle();
    expect(fetched.mock.calls.some(([url]) => url === "/stockpile/add")).toBe(true);
  });

  it("is not relevant without an offer or an add", async () => {
    await show(meta, "full", hub({ offer: null, added: [] }));
    expect(document.querySelector('[data-slot="stockpile"]')).toBeNull();
  });
});
