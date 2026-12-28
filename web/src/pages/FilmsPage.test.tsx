import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Films } from "../api/films";
import type { StreamingNow } from "../api/streaming";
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

describe("FilmsView local article link", () => {
  it("shows Read locally only for films with an ark_url", () => {
    const films = data();
    films.films[0] = { ...films.films[0]!, ark_url: "http://kiwix/c/Newest" };
    render(<FilmsView films={films} now={NOW} />);
    const links = screen.getAllByRole("link", { name: "Read locally" });
    expect(links).toHaveLength(1);
    expect(links[0]!.getAttribute("href")).toBe("http://kiwix/c/Newest");
  });

  it("shows no link when Ark is off", () => {
    render(<FilmsView films={data()} now={NOW} />);
    expect(screen.queryByRole("link", { name: "Read locally" })).toBeNull();
  });
});

describe("FilmsView watchlist", () => {
  const film = { year: 2001, services: [], other_services: [], checked: true, on_shelf: false, in_radarr: false };
  const watchlist = [
    { ...film, title: "Wished", link: "https://boxd.it/w", services: ["Netflix"], on_shelf: true },
    { ...film, title: "Nowhere", link: "https://boxd.it/n", other_services: ["Viaplay"] },
    { ...film, title: "Queued", link: "https://boxd.it/q", in_radarr: true },
  ];
  const show = (onAdd = vi.fn(async () => {}), canAdd = true) =>
    render(<FilmsView films={data({ watchlist, can_add: canAdd })} now={NOW} onAdd={onAdd} />);
  const row = (name: string) => within(screen.getByRole("link", { name }).closest("li")!);

  it("lists every film with where to watch it", () => {
    show();
    expect(screen.getByRole("region", { name: "Watchlist (3)" })).toBeInTheDocument();
    expect(row("Wished").getByText("On your shelf · Netflix")).toBeInTheDocument();
    expect(row("Nowhere").getByText("Not on your services · elsewhere: Viaplay")).toBeInTheDocument();
    expect(row("Queued").getByText("In Radarr")).toBeInTheDocument();
  });

  it("offers Radarr only for films with nowhere to watch them", async () => {
    const onAdd = vi.fn(async () => {});
    show(onAdd);
    expect(screen.getAllByRole("button", { name: "Add to Radarr" })).toHaveLength(1);
    fireEvent.click(row("Nowhere").getByRole("button", { name: "Add to Radarr" }));
    expect(onAdd).toHaveBeenCalledWith("https://boxd.it/n");
    expect(await row("Nowhere").findByText("Added to Radarr")).toBeInTheDocument();
  });

  it("says so when adding fails and lets you retry", async () => {
    show(vi.fn(async () => Promise.reject(new Error("radarr is down"))));
    fireEvent.click(screen.getByRole("button", { name: "Add to Radarr" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("radarr is down");
    expect(screen.getByRole("button", { name: "Add to Radarr" })).toBeEnabled();
  });

  it("has no buttons when Radarr is not set up, and no section when empty", () => {
    const { unmount } = show(undefined, false);
    expect(screen.queryByRole("button", { name: "Add to Radarr" })).toBeNull();
    unmount();
    render(<FilmsView films={data({ watchlist: [] })} now={NOW} />);
    expect(screen.queryByRole("region", { name: /Watchlist/ })).toBeNull();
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

  it("shows a Now streaming list with attribution when films arrived", () => {
    const streaming: StreamingNow = {
      films: [{ title: "Alpha", year: 2020, link: "https://boxd.it/x", available_since: "2026-11-23", services: ["Netflix"] }],
      attribution: "Streaming data from JustWatch, via TMDB.",
      as_of: "2026-11-25T03:00:00Z",
      stale: false,
    };
    render(<FilmsView films={data()} now={NOW} streaming={streaming} />);
    const section = screen.getByRole("region", { name: "Now streaming" });
    expect(within(section).getByRole("link", { name: /Alpha/ })).toHaveAttribute("href", "https://boxd.it/x");
    expect(within(section).getByText(/Netflix/)).toBeInTheDocument();
    expect(within(section).getByText(/JustWatch, via TMDB/)).toBeInTheDocument();
  });

  it("hides Now streaming when empty, missing or stale", () => {
    const empty: StreamingNow = { films: [], attribution: "x", as_of: "2026-11-25T03:00:00Z", stale: false };
    for (const s of [empty, null, undefined]) {
      const { unmount } = render(<FilmsView films={data()} now={NOW} streaming={s} />);
      expect(screen.queryByRole("region", { name: "Now streaming" })).not.toBeInTheDocument();
      expect(screen.queryByText(/JustWatch/)).not.toBeInTheDocument();
      unmount();
    }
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

  it("shows this month's contrarian pick with its verdict buttons", async () => {
    const pick = {
      id: 7, month: "2026-12", tmdb_id: 10, title: "Stalker", year: 1979, poster_path: null,
      reason: "Du har aldrig set noget fra før 1980.", available_on: "streaming", verdict: null, verdict_at: null,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.startsWith("/films")) return Promise.resolve(new Response(JSON.stringify(data())));
        if (url === "/contrarian") return Promise.resolve(new Response(JSON.stringify(pick)));
        return Promise.resolve(new Response("", { status: 404 }));
      }),
    );
    render(<FilmsPage />);
    expect(await screen.findByRole("heading", { name: /Stalker/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not for me" })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
