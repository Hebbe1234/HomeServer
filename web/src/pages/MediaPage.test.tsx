import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MediaItem, MediaShelves } from "../api/media";
import MediaPage from "./MediaPage";

function item(id: string, title: string, extra: Partial<MediaItem> = {}): MediaItem {
  return {
    id,
    kind: "movie",
    title,
    year: 2020,
    genres: ["Drama"],
    overview: "A plot.",
    runtime_min: 124,
    rating: 7.5,
    official_rating: "PG",
    has_poster: true,
    added: "2026-12-01T10:00:00Z",
    ...extra,
  };
}

const SHELVES: MediaShelves = {
  hero: item("a".repeat(32), "Perfect Days", { overview: "A Tokyo cleaner finds beauty." }),
  recent: [item("a".repeat(32), "Perfect Days"), item("b".repeat(32), "No Poster", { has_poster: false })],
  genres: [{ genre: "Drama", items: [item("a".repeat(32), "Perfect Days")] }],
  total: 2,
  as_of: "2026-12-11T11:00:00Z",
  stale: false,
};

function answer(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status }))));
}

afterEach(() => vi.unstubAllGlobals());

describe("MediaPage", () => {
  it("shows the hero, the recent row and a genre row", async () => {
    answer(200, SHELVES);
    render(<MediaPage />);
    const hero = await screen.findByRole("region", { name: "Featured" });
    expect(within(hero).getByRole("heading", { name: "Perfect Days" })).toBeInTheDocument();
    expect(within(hero).getByText("A Tokyo cleaner finds beauty.")).toBeInTheDocument();
    expect(within(hero).getByText("Film · 2020 · 2 h 4 min · PG")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Recently added" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Drama" })).toBeInTheDocument();
  });

  it("loads posters lazily through the hub and shows a placeholder when there is none", async () => {
    answer(200, SHELVES);
    render(<MediaPage />);
    const recent = await screen.findByRole("region", { name: "Recently added" });
    const poster = within(recent).getByAltText("Perfect Days");
    expect(poster).toHaveAttribute("src", `/media/${"a".repeat(32)}/poster`);
    expect(poster).toHaveAttribute("loading", "lazy");
    expect(within(recent).getByRole("img", { name: "No Poster" })).toHaveTextContent("No Poster");
  });

  it("shows a friendly empty state on 404", async () => {
    answer(404, { detail: "no media data yet" });
    render(<MediaPage />);
    expect(await screen.findByText(/No media yet/)).toBeInTheDocument();
  });

  it("notes stale data", async () => {
    answer(200, { ...SHELVES, stale: true });
    render(<MediaPage />);
    expect(await screen.findByText("This data is out of date.")).toBeInTheDocument();
  });

  it("shows an error when the hub is unreachable", async () => {
    answer(500, {});
    render(<MediaPage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
