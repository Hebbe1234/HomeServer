import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { Films } from "../../api/films";
import { resetAnswered } from "../answered";
import { loadMedia, MediaPage } from "./testMedia";

const wish = { year: 2001, services: [], other_services: [], checked: true, on_shelf: false, in_radarr: false, tmdb_id: null };

const FILMS: Films = {
  films: [
    { title: "Newest", year: 2025, rating: 4.5, rewatch: false, watched: "2026-11-22", link: "https://boxd.it/a", tmdb_id: 11 },
    { title: "Again", year: 1999, rating: null, rewatch: true, watched: "2026-11-10", link: "https://boxd.it/b", tmdb_id: null },
  ],
  monthly_counts: [{ month: 11, count: 2 }],
  year: 2026,
  average_rating: 4.25,
  as_of: "2026-11-25T11:50:00Z",
  stale: false,
  can_add: true,
  watchlist: [
    { ...wish, title: "Wished", link: "https://boxd.it/w", services: ["Netflix"], on_shelf: true, genres: ["Comedy"] },
    { ...wish, title: "Nowhere", link: "https://boxd.it/n", other_services: ["Viaplay"], tmdb_id: 12, genres: ["Horror"] },
  ],
};

const STREAMING = {
  films: [{ title: "Alpha", year: 2020, link: "https://boxd.it/x", available_since: "2026-11-23", services: ["Netflix"], tmdb_id: 13, genres: ["Horror"] }],
  attribution: "Streaming data from JustWatch, via TMDB.",
  as_of: "2026-11-25T03:00:00Z",
  stale: false,
};

const PICK = {
  id: 7, month: "2026-12", tmdb_id: 10, title: "Stalker", year: 1979, poster_path: null,
  reason: "Nothing before 1980 yet.", available_on: "streaming", verdict: null, verdict_at: null,
};

const TRIM = { candidates: [{ key: "k", title: "Old Film", service: "radarr", size_gb: 8, score: 1, reason: "Seen it" }] };

/** Answer each hub URL from `routes`; anything else is a 404. */
function hub(routes: Record<string, unknown>, guest = false) {
  const all: Record<string, unknown> = { "/guest-mode": { active: guest, reason: null, until: null }, ...routes };
  const fetch = vi.fn((url: string) => {
    const path = url.split("?")[0]!;
    return Promise.resolve(path in all ? new Response(JSON.stringify(all[path])) : new Response("{}", { status: 404 }));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const EVERYTHING = { "/films": FILMS, "/streaming/now": STREAMING, "/contrarian": PICK, "/shelf-trim": TRIM };

beforeAll(loadMedia, 30_000);
afterEach(() => {
  vi.unstubAllGlobals();
  resetAnswered();
  window.location.hash = "";
});

// The first test draws every section at once, which takes long on a busy machine.
const region = (name: string | RegExp) => screen.findByRole("region", { name }, { timeout: 5000 });
const tile = (row: HTMLElement, title: string) => within(row).getByRole("button", { name: new RegExp(title) });

describe("MediaPage film lists", () => {
  it("shows now streaming, the watchlist and recently watched as poster rows", async () => {
    hub(EVERYTHING);
    render(<MediaPage />);
    const streaming = await region("Now streaming");
    expect(within(streaming).getByAltText("Alpha")).toHaveAttribute("src", "/films/poster/13");
    expect(within(streaming).getByText("Netflix")).toBeInTheDocument();
    expect(screen.queryByText(/TMDB|JustWatch/)).not.toBeInTheDocument();
    const watchlist = await region("Watchlist (2)");
    expect(within(watchlist).getByText("On your shelf · Netflix")).toBeInTheDocument();
    expect(within(watchlist).getByText("Not on your services · elsewhere: Viaplay")).toBeInTheDocument();
    const recent = await region("Recently watched");
    expect(within(recent).getByText(/★★★★½/)).toBeInTheDocument();
    expect(within(recent).getByText(/Rewatch/)).toBeInTheDocument();
    expect(screen.getByText("2 films in 2026, average 4.25 of 5")).toBeInTheDocument();
    expect(screen.getByLabelText("Films per month")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Stalker/ })).toBeInTheDocument();
  });

  it("uses a title tile when there is no poster or it will not load", async () => {
    hub(EVERYTHING);
    render(<MediaPage />);
    const recent = await region("Recently watched");
    expect(within(recent).getByRole("img", { name: "Again" })).toHaveTextContent("Again");
    fireEvent.error(within(recent).getByAltText("Newest"));
    expect(within(recent).getByRole("img", { name: "Newest" })).toHaveTextContent("Newest");
  });

  it("links a film to each service it is on, saying which links are only a search", async () => {
    const watch = [
      { service: "Disney Plus", url: "https://www.disneyplus.com/browse/entity-a", direct: true },
      { service: "HBO Max", url: "https://www.hbomax.com/search/result?q=Wished", direct: false },
    ];
    const films = { ...FILMS, watchlist: [{ ...FILMS.watchlist![0]!, watch }] };
    hub({ ...EVERYTHING, "/films": films });
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(tile(await region("Watchlist (1)"), "Wished"));
    const dialog = screen.getByRole("dialog", { name: "Wished" });
    expect(within(dialog).getByRole("link", { name: "Disney+" })).toHaveAttribute("href", watch[0]!.url);
    expect(within(dialog).getByRole("link", { name: "Search HBO Max" })).toHaveAttribute("href", watch[1]!.url);
  });

  it("opens a film with its links, and adds it to Radarr only once", async () => {
    const fetch = hub({ ...EVERYTHING, "/films/watchlist/add": { status: "added" } });
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(tile(await region("Watchlist (2)"), "Nowhere"));
    let dialog = screen.getByRole("dialog", { name: "Nowhere" });
    expect(within(dialog).getByRole("link", { name: "Letterboxd" })).toHaveAttribute("href", "https://boxd.it/n");
    await user.click(within(dialog).getByRole("button", { name: "Add to Radarr" }));
    expect(await within(dialog).findByText("Added to Radarr")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/films/watchlist/add", expect.objectContaining({ body: JSON.stringify({ link: "https://boxd.it/n" }) }));
    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    await user.click(tile(screen.getByRole("region", { name: "Watchlist (2)" }), "Nowhere"));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: "Add to Radarr" })).not.toBeInTheDocument();
  });

  it("says why adding failed and lets you retry", async () => {
    hub(EVERYTHING);
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(tile(await region("Watchlist (2)"), "Nowhere"));
    await user.click(screen.getByRole("button", { name: "Add to Radarr" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not added");
    expect(screen.getByRole("button", { name: "Add to Radarr" })).toBeEnabled();
  });

  it("offers no Radarr button for a film you can already watch", async () => {
    hub(EVERYTHING);
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(tile(await region("Recently watched"), "Newest"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: "Add to Radarr" })).not.toBeInTheDocument();
  });

  it("shows a film's short description when you open it", async () => {
    hub({ ...EVERYTHING, "/films/details/12": { overview: "A man goes nowhere.", runtime_min: 102, rating: 7.4, directors: ["Sofia"], cast: ["Ann", "Bo"], genres: [], seasons: null } });
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(tile(await region("Watchlist (2)"), "Nowhere"));
    expect(await within(screen.getByRole("dialog")).findByText("A man goes nowhere.")).toBeInTheDocument();
    expect(screen.getByText("1 h 42 min · ★ 7.4")).toBeInTheDocument();
    expect(screen.getByText("Directed by Sofia")).toBeInTheDocument();
    expect(screen.getByText("With Ann, Bo")).toBeInTheDocument();
  });

  it("asks for no description of a film TMDB does not know", async () => {
    const fetch = hub(EVERYTHING);
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(tile(await region("Watchlist (2)"), "Wished"));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(fetch.mock.calls.some(([url]) => String(url).startsWith("/films/details"))).toBe(false);
  });

  it("finds films from your lists when you search", async () => {
    hub(EVERYTHING);
    const user = userEvent.setup();
    render(<MediaPage />);
    await region("Watchlist (2)");
    await user.type(await screen.findByRole("searchbox", { name: "Search media" }), "now");
    const found = screen.getByRole("region", { name: "Watchlist (1)" });
    expect(within(found).getByText("Nowhere")).toBeInTheDocument();
    expect(within(found).queryByText("Newest")).not.toBeInTheDocument();
  });

  it("filters now streaming and the watchlist by genre, with their genres on offer", async () => {
    hub(EVERYTHING);
    const user = userEvent.setup();
    render(<MediaPage />);
    await region("Watchlist (2)");
    await user.click(screen.getByRole("button", { name: "Genre" }));
    await user.click(screen.getByRole("button", { name: "Horror" }));
    expect(within(screen.getByRole("region", { name: "Now streaming" })).getByText("Alpha")).toBeInTheDocument();
    const watchlist = screen.getByRole("region", { name: "Watchlist (1)" });
    expect(within(watchlist).getByText("Nowhere")).toBeInTheDocument();
    expect(within(watchlist).queryByText("Wished")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Recently watched" })).not.toBeInTheDocument();
  });

  it("still shows the film lists when the library cannot be read", async () => {
    hub(EVERYTHING);
    render(<MediaPage />);
    expect(await screen.findByText(/No media yet/)).toBeInTheDocument();
    expect(await region("Watchlist (2)")).toBeInTheDocument();
  });

  it("keeps the film lists away from guests", async () => {
    const fetch = hub(EVERYTHING, true);
    render(<MediaPage />);
    await screen.findByText(/No media yet/);
    expect(screen.queryByRole("region", { name: /Watchlist|Recently watched|Now streaming/ })).not.toBeInTheDocument();
    expect(fetch.mock.calls.some(([url]) => String(url).startsWith("/films"))).toBe(false);
  });

  it("has Leaving soon on the storage view, which a link can open directly", async () => {
    hub(EVERYTHING);
    render(<MediaPage view="storage" />);
    expect(await region("Leaving soon")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Storage" })).toHaveAttribute("aria-pressed", "true");
  });
});

const SERIES = [
  {
    title: "Seen Show", year: 2008, status: "completed", rating: 9, watched_episodes: 62, total_episodes: 62,
    last_watched_at: "2026-12-28T16:00:00Z", imdb_id: "tt1", tmdb_id: "1396",
  },
  {
    title: "Later Show", year: 2002, status: "plantowatch", rating: null, watched_episodes: 0, total_episodes: 60,
    last_watched_at: null, imdb_id: null, tmdb_id: null,
  },
];

describe("MediaPage series lists", () => {
  it("shows a row per list, with the series poster, and a search finds a series", async () => {
    hub({ ...EVERYTHING, "/series": SERIES });
    render(<MediaPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Series" }));
    const watched = await region("Series watched");
    expect(within(watched).getByAltText("Seen Show")).toHaveAttribute("src", "/series/poster/1396");
    expect(within(watched).getByText("★ 9/10 · all seen")).toBeInTheDocument();
    expect(tile(await region("Series watchlist"), "Later Show")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Watching" })).not.toBeInTheDocument();
    await userEvent.type(screen.getByRole("searchbox"), "seen sh");
    expect(tile(await region("Series watched"), "Seen Show")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Series watchlist" })).not.toBeInTheDocument();
  });

  it("asks for no series in guest mode", async () => {
    const fetch = hub({ ...EVERYTHING, "/series": SERIES }, true);
    render(<MediaPage />);
    await screen.findByText(/No media yet/);
    expect(screen.queryByRole("region", { name: "Series watched" })).not.toBeInTheDocument();
    expect(fetch.mock.calls.filter(([url]) => url === "/series").length).toBeLessThanOrEqual(1);
  });
});

describe("MediaPage type chips", () => {
  it("starts on Movies: film rows and no series rows, the other way round on Series", async () => {
    hub({ ...EVERYTHING, "/series": SERIES });
    render(<MediaPage />);
    await region("Watchlist (2)");
    expect(screen.getByRole("button", { name: "Movies" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("region", { name: "Series watched" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Series" }));
    expect(await region("Series watched")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Watchlist (2)" })).not.toBeInTheDocument();
  });
});
