import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MediaStorage } from "../../api/mediaStorage";
import { formatSize, StorageView } from "./StorageView";

const GB = 1024 ** 3;

const STORAGE: MediaStorage = {
  items: [
    {
      id: "s1",
      kind: "series",
      title: "Doctor Who",
      year: null,
      size_bytes: 17 * GB,
      seasons: [
        { number: 1, size_bytes: 12 * GB, episodes: 8 },
        { number: 0, size_bytes: 5 * GB, episodes: 1 },
      ],
    },
    { id: "m1", kind: "movie", title: "Come and See", year: 1985, size_bytes: 8 * GB, seasons: [] },
  ],
  movies_bytes: 8 * GB,
  series_bytes: 17 * GB,
  disk: { total_bytes: 200 * GB, used_bytes: 100 * GB, free_bytes: 90 * GB },
  as_of: "2026-12-28T09:00:00Z",
  stale: false,
};

function answer(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status }))));
}

const titles = () => within(screen.getByRole("list", { name: "Titles by size" })).getAllByRole("heading").map((h) => h.textContent);

afterEach(() => vi.unstubAllGlobals());

describe("formatSize", () => {
  it("picks a readable unit", () => {
    expect(formatSize(0)).toBe("0 MB");
    expect(formatSize(700 * 1024 ** 2)).toBe("700 MB");
    expect(formatSize(7.84 * GB)).toBe("7.8 GB");
    expect(formatSize(121.4 * GB)).toBe("121 GB");
    expect(formatSize(2.5 * 1024 * GB)).toBe("2.5 TB");
  });
});

describe("StorageView", () => {
  it("shows the disk split between movies, series, other files and free space", async () => {
    answer(200, STORAGE);
    render(<StorageView />);
    const disk = await screen.findByRole("region", { name: "Disk space" });
    expect(within(disk).getByText("90 GB free of 200 GB")).toBeInTheDocument();
    const legend = within(disk).getAllByRole("listitem").map((li) => li.textContent);
    expect(legend).toEqual(["Movies 8.0 GB", "Series 17 GB", "Other 75 GB", "Free 90 GB"]);
  });

  it("shows only the movie and series totals when the disk is unknown", async () => {
    answer(200, { ...STORAGE, disk: null });
    render(<StorageView />);
    const disk = await screen.findByRole("region", { name: "Disk space" });
    expect(within(disk).getByText("25 GB of movies and series")).toBeInTheDocument();
  });

  it("lists titles in the order given, with sizes", async () => {
    answer(200, STORAGE);
    render(<StorageView />);
    await screen.findByRole("list", { name: "Titles by size" });
    expect(titles()).toEqual(["Doctor Who", "Come and See"]);
    expect(screen.getByText("Film · 1985")).toBeInTheDocument();
    expect(screen.getByText("Series · 2 seasons · 9 episodes")).toBeInTheDocument();
  });

  it("opens a series to show its seasons", async () => {
    answer(200, STORAGE);
    const user = userEvent.setup();
    render(<StorageView />);
    const series = await screen.findByRole("button", { name: /Doctor Who/ });
    expect(series).toHaveAttribute("aria-expanded", "false");
    await user.click(series);
    const seasons = screen.getByRole("list", { name: "Seasons of Doctor Who" });
    expect(within(seasons).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Season 18 episodes12 GB",
      "Specials1 episode5.0 GB",
    ]);
    await user.click(series);
    expect(screen.queryByRole("list", { name: "Seasons of Doctor Who" })).not.toBeInTheDocument();
  });

  it("filters by type and title", async () => {
    answer(200, STORAGE);
    const user = userEvent.setup();
    render(<StorageView />);
    await user.click(await screen.findByRole("button", { name: "Movies" }));
    expect(titles()).toEqual(["Come and See"]);
    await user.type(screen.getByRole("searchbox", { name: "Search media" }), "zzz");
    expect(screen.getByText("Nothing matches these filters.")).toBeInTheDocument();
  });

  it("says so before the sizes have been read", async () => {
    answer(404, { detail: "no storage data yet" });
    render(<StorageView />);
    expect(await screen.findByText(/have not been read/)).toBeInTheDocument();
  });

  it("notes stale data and errors", async () => {
    answer(200, { ...STORAGE, stale: true });
    const view = render(<StorageView />);
    expect(await screen.findByText("These sizes are out of date.")).toBeInTheDocument();
    view.unmount();
    answer(500, {});
    render(<StorageView />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
