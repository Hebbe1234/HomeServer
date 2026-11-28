import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Films } from "../api/films";
import { dedupeFilms, FilmsPage, FilmsView, stars } from "./FilmsPage";

const NOW = new Date("2026-11-25T12:00:00");

function data(extra: Partial<Films> = {}): Films {
  return {
    films: [
      { title: "Newest", year: 2025, rating: 4.5, rewatch: false, watched: "2026-11-22", link: "https://boxd.it/a" },
      { title: "Again", year: 1999, rating: null, rewatch: true, watched: "2026-11-10", link: "https://boxd.it/b" },
    ],
    monthly_counts: [
      { month: 10, count: 1 },
      { month: 11, count: 2 },
    ],
    year: 2026,
    average_rating: 4.25,
    as_of: "2026-11-25T11:50:00Z",
    stale: false,
    ...extra,
  };
}

afterEach(() => vi.restoreAllMocks());

describe("stars", () => {
  it("renders whole and half stars", () => {
    expect(stars(4.5)).toBe("★★★★½");
    expect(stars(3)).toBe("★★★");
  });
});

describe("dedupeFilms", () => {
  it("drops the same watch listed twice", () => {
    const f = data().films[0]!;
    expect(dedupeFilms([f, { ...f }])).toHaveLength(1);
  });
});

describe("FilmsView", () => {
  it("shows entries, rewatch marker, link, average and months", () => {
    render(<FilmsView films={data()} now={NOW} />);
    expect(screen.getByText("Newest")).toBeInTheDocument();
    expect(screen.getByText("★★★★½")).toBeInTheDocument();
    expect(screen.getByText(/rewatch/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Newest/ })).toHaveAttribute("href", "https://boxd.it/a");
    expect(screen.getByText(/average 4\.3|average 4\.25/i)).toBeInTheDocument();
    const months = screen.getByLabelText("Films per month");
    expect(within(months).getByText("Nov")).toBeInTheDocument();
  });

  it("shows the stale banner", () => {
    render(<FilmsView films={data({ stale: true })} now={NOW} />);
    expect(screen.getByRole("status")).toHaveTextContent("out of date");
  });
});

describe("FilmsPage", () => {
  it("shows an error when the hub fails", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("", { status: 500 }))));
    render(<FilmsPage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
