import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "film-night")!;
const NOW = new Date(2027, 0, 1, 12, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const film = (title: string, extra = {}) => ({
  title,
  year: 1979,
  source: "cinema",
  seen: false,
  on_shelf: false,
  venue: null,
  start: null,
  url: null,
  ...extra,
});
const night = {
  cinema_on_watchlist: [film("Stalker", { venue: "Empire", start: "2027-01-01T19:00:00" })],
  shelf_on_watchlist: [film("Heat", { source: "shelf" })],
  shelf_other: [],
  as_of: "2026-12-29T10:00:00",
  stale: false,
};
const streaming = {
  films: ["Solaris", "Mirror", "Nostalghia"].map((title) => ({ title, services: ["MUBI"] })),
  attribution:
    "Streaming data from JustWatch, via TMDB. This product uses TMDB and the TMDB APIs " +
    "but is not endorsed, certified, or otherwise approved by TMDB.",
  as_of: "2026-12-29T10:00:00",
  stale: false,
};
const hub = { "/film-night": () => json(night), "/streaming/now": () => json(streaming) };

describe("film night section", () => {
  it("mini gives the cinema film, the arrivals and their source", async () => {
    await show(meta, "mini", hub);
    expect(screen.getByRole("heading", { name: "Film night" })).toBeInTheDocument();
    expect(lines()).toEqual([
      "Stalker: Friday 19:00, Empire",
      "New: Solaris +2 more",
    ]);
    expect(openLink()).toHaveAttribute("href", "#/x/film-night");
  });

  it("mini keeps the whole source notice behind the card's button", async () => {
    await show(meta, "mini", hub);
    fireEvent.click(screen.getByRole("button", { name: "About this data" }));
    expect(screen.getByText(streaming.attribution)).toBeInTheDocument();
  });

  it("mini falls back to the shelf", async () => {
    await show(meta, "mini", { "/film-night": () => json({ ...night, cinema_on_watchlist: [] }) });
    expect(lines()).toEqual(["On your shelf: Heat"]);
    expect(screen.queryByRole("button")).toBeNull();
    expect(openLink()).not.toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is the film night card", async (view) => {
    await show(meta, view, hub);
    const card = screen.getByRole("region", { name: "Film night" });
    expect(card).toHaveTextContent("Stalker is at Empire Friday 19:00, and Heat is on your shelf");
    expect(card).toHaveTextContent("New on your services: Solaris (MUBI), Mirror (MUBI), Nostalghia (MUBI)");
  });

  it("is not relevant on a Tuesday", async () => {
    vi.setSystemTime(new Date(2026, 11, 29, 12, 0, 0));
    await show(meta, "full", hub);
    expect(document.querySelector('[data-slot="film-night"]')).toBeNull();
    expect(meta.folds).toBe(true);
  });
});
