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
      marked: false,
      seasons: [
        { number: 1, size_bytes: 12 * GB, episodes: 8, marked: false },
        { number: 0, size_bytes: 5 * GB, episodes: 1, marked: false },
      ],
    },
    { id: "m1", kind: "movie", title: "Come and See", year: 1985, size_bytes: 8 * GB, seasons: [], marked: false },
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
    expect(screen.getByText("Series · 1 season · 9 episodes")).toBeInTheDocument();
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

describe("marking for deletion", () => {
  /** A hub that keeps the marks and records every write. */
  function hub(failed: { title: string; reason: string }[] = []) {
    const state = structuredClone(STORAGE);
    const writes: [string, string, unknown][] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        if (method === "GET") return Promise.resolve(new Response(JSON.stringify(state)));
        const body = typeof init?.body === "string" ? (JSON.parse(init.body) as { items: { id: string; season: number | null }[] }) : null;
        writes.push([method, url, body]);
        if (url === "/media/marks/delete" && body) {
          const deleted = failed.length ? [] : body.items;
          state.items = state.items.filter((i) => !deleted.some((d) => d.id === i.id && d.season === null));
          return Promise.resolve(new Response(JSON.stringify({ deleted, failed, freed_bytes: 0 })));
        }
        const [path, query] = url.split("?");
        const item = state.items.find((i) => path!.endsWith(i.id));
        const season = item?.seasons.find((s) => query === `season=${s.number}`);
        const target = query ? season : item;
        if (target) target.marked = method === "PUT";
        return Promise.resolve(new Response(null, { status: 204 }));
      }),
    );
    return writes;
  }

  const box = (title: string) => screen.findByRole("checkbox", { name: `Mark ${title} for deletion` });

  it("saves marks and totals them", async () => {
    const writes = hub();
    const user = userEvent.setup();
    render(<StorageView />);
    await user.click(await box("Doctor Who"));
    await user.click(await box("Come and See"));
    expect(screen.getByText("2 marked · 25 GB")).toBeInTheDocument();
    await user.click(await box("Doctor Who"));
    expect(screen.getByText("1 marked · 8.0 GB")).toBeInTheDocument();
    expect(writes.map(([m, u]) => `${m} ${u}`)).toEqual([
      "PUT /media/marks/s1",
      "PUT /media/marks/m1",
      "DELETE /media/marks/s1",
    ]);
  });

  it("deletes only after a confirmation", async () => {
    const writes = hub();
    const user = userEvent.setup();
    render(<StorageView />);
    await user.click(await box("Come and See"));
    await user.click(screen.getByRole("button", { name: "Delete marked" }));
    const dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByRole("listitem").textContent).toBe("Come and See (8.0 GB)");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(writes).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Delete marked" }));
    await user.click(screen.getByRole("button", { name: "Yes, delete permanently" }));
    expect(writes[1]).toEqual(["POST", "/media/marks/delete", { items: [{ id: "m1", season: null }], confirm: true }]);
    await screen.findByText("Deleted 1 item.");
    expect(titles()).toEqual(["Doctor Who"]);
    expect(screen.queryByRole("button", { name: "Delete marked" })).not.toBeInTheDocument();
  });

  it("says which titles could not be deleted", async () => {
    hub([{ title: "Come and See", reason: "not found in Radarr" }]);
    const user = userEvent.setup();
    render(<StorageView />);
    await user.click(await box("Come and See"));
    await user.click(screen.getByRole("button", { name: "Delete marked" }));
    await user.click(screen.getByRole("button", { name: "Yes, delete permanently" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Come and See: not found in Radarr");
    expect(screen.getByText("1 marked · 8.0 GB")).toBeInTheDocument();
  });

  it("marks and deletes a single season", async () => {
    const writes = hub();
    const user = userEvent.setup();
    render(<StorageView />);
    await user.click(await screen.findByRole("button", { name: /Doctor Who/ }));
    await user.click(screen.getByRole("checkbox", { name: "Mark Doctor Who, Season 1 for deletion" }));
    expect(screen.getByText("1 marked · 12 GB")).toBeInTheDocument();
    expect(screen.getByText(/1 season marked/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete marked" }));
    const dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByRole("listitem").textContent).toBe("Doctor Who, Season 1 (12 GB)");
    await user.click(within(dialog).getByRole("button", { name: "Yes, delete permanently" }));
    expect(writes.map(([m, u]) => `${m} ${u}`)).toEqual(["PUT /media/marks/s1?season=1", "POST /media/marks/delete"]);
    expect(writes[1]![2]).toEqual({ items: [{ id: "s1", season: 1 }], confirm: true });
  });

  it("covers the seasons when the whole series is marked", async () => {
    hub();
    const user = userEvent.setup();
    render(<StorageView />);
    await user.click(await screen.findByRole("button", { name: /Doctor Who/ }));
    await user.click(screen.getByRole("checkbox", { name: "Mark Doctor Who, Season 1 for deletion" }));
    await user.click(await box("Doctor Who"));
    const season = screen.getByRole("checkbox", { name: "Mark Doctor Who, Specials for deletion" });
    expect(season).toBeChecked();
    expect(season).toBeDisabled();
    expect(screen.getByText("1 marked · 17 GB")).toBeInTheDocument();
  });
});
