import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { MediaItem, MediaShelves } from "../../api/media";
import { loadMedia, MediaPage } from "./testMedia";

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
  items: [
    item("a".repeat(32), "Perfect Days"),
    item("b".repeat(32), "No Poster", { has_poster: false, genres: ["Comedy"] }),
    item("c".repeat(32), "Long Show", { kind: "series", genres: ["Drama", "Comedy"], overview: "Many seasons." }),
  ],
  total: 3,
  as_of: "2026-12-11T11:00:00Z",
  stale: false,
};

function answer(status: number, body: unknown) {
  // Only the library answers like this; the film lists on the same page have no data.
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/media" || url === "/media/storage" ? new Response(JSON.stringify(body), { status }) : new Response("{}", { status: 404 }),
      ),
    ),
  );
}

beforeAll(loadMedia, 30_000);
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("MediaPage", () => {
  it("shows the hero, the local rows, with no per-genre rows", async () => {
    answer(200, SHELVES);
    render(<MediaPage />);
    const hero = await screen.findByRole("region", { name: "Featured" });
    expect(within(hero).getByRole("heading", { name: "Perfect Days" })).toBeInTheDocument();
    expect(within(hero).getByText("A Tokyo cleaner finds beauty.")).toBeInTheDocument();
    expect(within(hero).getByText("Film · 2020 · 2 h 4 min · PG")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Local movies" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Drama" })).not.toBeInTheDocument();
  });

  it("splits the library into local movies, newest first, and local series", async () => {
    const [first, second, show] = SHELVES.items;
    answer(200, { ...SHELVES, recent: [], items: [{ ...first!, added: "2026-11-01T00:00:00Z" }, second!, show!] });
    render(<MediaPage />);
    await userEvent.click(await screen.findByRole("button", { name: "All" }));
    const movies = await screen.findByRole("region", { name: "Local movies" });
    const titles = within(movies).getAllByRole("button").map((b) => b.textContent);
    expect(titles[0]).toContain("No Poster");
    expect(titles[1]).toContain("Perfect Days");
    expect(titles).toHaveLength(2);
    expect(within(screen.getByRole("region", { name: "Local series" })).getByRole("button", { name: /Long Show/ })).toBeInTheDocument();
  });

  it("offers Jellyfin from the hero and from a title's dialog, when there is an address", async () => {
    const jellyfin_web = "https://jellyfin.hub.example.com/web/#/details?id=";
    answer(200, { ...SHELVES, jellyfin_web });
    const user = userEvent.setup();
    render(<MediaPage />);
    const href = jellyfin_web + "a".repeat(32);
    const hero = await screen.findByRole("region", { name: "Featured" });
    expect(within(hero).getByRole("link", { name: "Watch on Jellyfin" })).toHaveAttribute("href", href);
    await user.click(within(screen.getByRole("region", { name: "Local movies" })).getByRole("button", { name: /Perfect Days/ }));
    expect(within(screen.getByRole("dialog")).getByRole("link", { name: "Watch on Jellyfin" })).toHaveAttribute("href", href);
  });

  it("loads posters lazily through the hub and shows a placeholder when there is none", async () => {
    answer(200, SHELVES);
    render(<MediaPage />);
    const recent = await screen.findByRole("region", { name: "Local movies" });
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

  it("filters by title as you type, over all items", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(await screen.findByRole("button", { name: "All" }));
    await user.type(screen.getByRole("searchbox", { name: "Search media" }), "long");
    const results = screen.getByRole("region", { name: "Results" });
    expect(within(results).getByText("Long Show")).toBeInTheDocument();
    expect(within(results).queryByText("Perfect Days")).not.toBeInTheDocument();
  });

  it("combines type and genre filters and shows a message when nothing matches", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(await screen.findByRole("button", { name: "Series" }));
    await user.click(screen.getByRole("button", { name: "Genre" }));
    await user.click(screen.getByRole("button", { name: "Comedy" }));
    const results = screen.getByRole("region", { name: "Results" });
    expect(within(results).getByText("Long Show")).toBeInTheDocument();
    expect(within(results).queryByText("No Poster")).not.toBeInTheDocument();
    await user.type(screen.getByRole("searchbox", { name: "Search media" }), "zzz");
    expect(screen.getByText("Nothing matches these filters.")).toBeInTheDocument();
  });

  it("keeps genre chips hidden until Genre is pressed, then shows the chosen one on the button", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    const toggle = await screen.findByRole("button", { name: "Genre" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Comedy" })).not.toBeInTheDocument();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "Comedy" }));
    expect(screen.queryByRole("button", { name: "Comedy" })).not.toBeInTheDocument();
    expect(toggle).toHaveAccessibleName("Genre: Comedy");
    expect(toggle).toHaveAttribute("aria-pressed", "true");

    await user.click(toggle);
    await user.click(screen.getByRole("button", { name: "Comedy" }));
    expect(toggle).toHaveAccessibleName("Genre");
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("region", { name: "Results" })).not.toBeInTheDocument();
  });

  it("adds director and cast to a library title, from its TMDB id", async () => {
    const details = { overview: null, runtime_min: 1, rating: 1, directors: ["Wim"], cast: ["Koji"], genres: [], seasons: null };
    const items = [{ ...SHELVES.items[0]!, tmdb_id: 976893 }];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        const body = url === "/media" ? { ...SHELVES, items } : url === "/films/details/976893?kind=movie" ? details : null;
        return Promise.resolve(new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 }));
      }),
    );
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(within(await screen.findByRole("region", { name: "Local movies" })).getByRole("button", { name: /Perfect Days/ }));
    const dialog = screen.getByRole("dialog");
    expect(await within(dialog).findByText("Directed by Wim")).toBeInTheDocument();
    expect(within(dialog).getByText("With Koji")).toBeInTheDocument();
    expect(within(dialog).getByText(/★ 7\.5/)).toBeInTheDocument(); // the library's own facts stay
  });

  it("leaves out a length of zero, which Jellyfin reports for some series", async () => {
    answer(200, { ...SHELVES, items: [item("c".repeat(32), "Long Show", { kind: "series", runtime_min: 0 })] });
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.click(await screen.findByRole("button", { name: "Series" }));
    await user.click(within(await screen.findByRole("region", { name: "Local series" })).getByRole("button", { name: /Long Show/ }));
    expect(screen.getByRole("dialog")).not.toHaveTextContent("0 min");
  });

  it("opens a detail dialog on tap and closes it with Escape", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    const row = await screen.findByRole("region", { name: "Local movies" });
    await user.click(within(row).getByRole("button", { name: /Perfect Days/ }));
    const dialog = screen.getByRole("dialog", { name: "Perfect Days" });
    expect(within(dialog).getByText("A plot.")).toBeInTheDocument();
    expect(within(dialog).getByText(/7\.5/)).toBeInTheDocument();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("closes the dialog by tapping outside and keeps focus inside it", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    const row = await screen.findByRole("region", { name: "Local movies" });
    await user.click(within(row).getByRole("button", { name: /Perfect Days/ }));
    const dialog = screen.getByRole("dialog");
    const close = within(dialog).getByRole("button", { name: "Close" });
    expect(close).toHaveFocus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.click(screen.getByTestId("media-dialog-backdrop"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("switches to the storage view and back", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          url === "/media"
            ? new Response(JSON.stringify(SHELVES), { status: 200 })
            : new Response(JSON.stringify({ detail: "no data yet" }), { status: 404 }),
        ),
      ),
    );
    const user = userEvent.setup();
    render(<MediaPage />);
    await screen.findByRole("region", { name: "Local movies" });
    await user.click(screen.getByRole("button", { name: "Storage" }));
    expect(await screen.findByText(/have not been read/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Local movies" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Browse" }));
    expect(screen.getByRole("region", { name: "Local movies" })).toBeInTheDocument();
  });

  it.each([404, 500])("keeps the storage view reachable when the shelves answer %i", async (status) => {
    answer(status, {});
    const user = userEvent.setup();
    render(<MediaPage />);
    await screen.findByText(status === 404 ? /No media yet/ : /Could not reach Media/);
    await user.click(screen.getByRole("button", { name: "Storage" }));
    expect(screen.queryByText(/No media yet|Could not reach Media/)).not.toBeInTheDocument();
  });
});
