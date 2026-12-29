import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { json, settle } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show, showPair } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "stockpile")!;
const NOW = new Date(2026, 11, 29, 12, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  resetAnswered();
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const offer = {
  offer: {
    text: "Rain on Saturday. Add 3 watchlist films to the shelf? (Heat, Dune, Alien)",
    total_gb: 12.4,
    films: ["Heat", "Dune", "Alien"].map((title, i) => ({ tmdb_id: i, title, size_gb: 4 })),
  },
  added: [],
};
const added = { offer: null, added: ["Heat", "Dune"].map((title, i) => ({ id: i + 1, tmdb_id: i, title, size_gb: 4 })) };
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
    expect(screen.getByText("Rain on Saturday. Add 3 watchlist films to the shelf? (Heat, Dune, Alien)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await settle();
    expect(fetched.mock.calls.some(([url]) => url === "/stockpile/add")).toBe(true);
  });

  it("an add and an undo in one copy reach the other at once", async () => {
    let body: unknown = offer;
    await showPair(meta, {
      "/stockpile": () => json(body),
      "POST /stockpile/add": () => ((body = added), json({})),
      "POST /stockpile/undo": () => ((body = offer), json({})),
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Add" })[0]!);
    await settle();
    expect(screen.queryByRole("button", { name: "Add" })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "Undo" })[1]!);
    await settle();
    expect(screen.getAllByRole("button", { name: "Add" })).toHaveLength(2);
  });

  it("is not relevant without an offer or an add", async () => {
    await show(meta, "full", hub({ offer: null, added: [] }));
    expect(document.querySelector('[data-slot="stockpile"]')).toBeNull();
  });
});
