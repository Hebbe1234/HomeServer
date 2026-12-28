import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

  it("filters by title as you type, over all items", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    await user.type(await screen.findByRole("searchbox", { name: "Search media" }), "long");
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

  it("opens a detail dialog on tap and closes it with Escape", async () => {
    answer(200, SHELVES);
    const user = userEvent.setup();
    render(<MediaPage />);
    const row = await screen.findByRole("region", { name: "Drama" });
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
    const row = await screen.findByRole("region", { name: "Drama" });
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
    await screen.findByRole("region", { name: "Recently added" });
    await user.click(screen.getByRole("button", { name: "Storage" }));
    expect(await screen.findByText(/have not been read/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Recently added" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Browse" }));
    expect(screen.getByRole("region", { name: "Recently added" })).toBeInTheDocument();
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
