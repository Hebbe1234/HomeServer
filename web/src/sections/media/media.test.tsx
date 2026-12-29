import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { LayoutProvider } from "../../hooks/useLayout";
import { Area } from "../Area";
import { resetAnswered } from "../answered";
import { PageData } from "../PageData";
import { showSections } from "../showSections";
import { calls, docOf, fakeHub, hubDoc, json, place, renderWith, settle, type Handler } from "../testHub";
import type { View } from "../types";
import { catalog } from "../catalog";
import { loadSections } from "../loadSections";
import { mediaCatalog } from "./catalog";
import { MEDIA_POLL_MS } from "./library";
import MediaScreen from "./MediaScreen";

// Fetched once before, so that no test waits for the section code on a busy machine: every section,
// as some tests draw the whole app.
beforeAll(loadSections, 60_000);
afterEach(() => {
  cleanup();
  resetAnswered();
  localStorage.clear();
  window.location.hash = "";
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const MB = 1024 ** 3;
const title = (id: string, name: string, kind: "movie" | "series", added: string) => ({
  id: id.repeat(32),
  kind,
  title: name,
  year: 2023,
  genres: ["Drama"],
  overview: "A Tokyo cleaner finds beauty in the small things of an ordinary working day.",
  runtime_min: 124,
  rating: 7.9,
  official_rating: "PG",
  has_poster: true,
  added,
});

const movies = Array.from({ length: 8 }, (_, i) => title(String(i), `Film ${i}`, "movie", `2026-12-0${i + 1}T10:00:00Z`));
const show = title("a", "The Long Show About Very Little", "series", "2026-12-10T10:00:00Z");
const SHELVES = {
  hero: movies[7],
  recent: movies,
  items: [...movies, show],
  total: 9,
  as_of: "2026-12-29T08:00:00Z",
  stale: false,
  jellyfin_web: "https://jellyfin.hub.example.com/web/#/details?id=",
};

const wish = { year: 2001, services: [], other_services: [], checked: true, on_shelf: false, in_radarr: false, tmdb_id: null };
const FILMS = {
  films: [{ title: "The Zone of Interest", year: 2023, rating: 4.5, rewatch: false, watched: "2026-11-22", link: "https://boxd.it/a" }],
  monthly_counts: [{ month: 11, count: 1 }],
  year: 2026,
  average_rating: 4.5,
  as_of: "2026-12-28T11:50:00Z",
  stale: false,
  can_add: true,
  watchlist: [
    { ...wish, title: "All We Imagine as Light", link: "https://boxd.it/w" },
    { ...wish, title: "Older Wish", link: "https://boxd.it/o" },
  ],
};
const STREAMING = {
  films: [{ title: "Evil Does Not Exist", year: 2023, link: "https://boxd.it/x", available_since: "2026-12-23", services: ["MUBI"] }],
  attribution: "Streaming data from JustWatch, via TMDB.",
  as_of: "2026-12-29T03:00:00Z",
  stale: false,
};
const PICK = {
  id: 7, month: "2026-12", tmdb_id: 10, title: "Stalker", year: 1979, poster_path: null,
  reason: "Nothing before 1980 yet.", available_on: "streaming", verdict: null, verdict_at: null,
};
const TRIM = {
  candidates: ["One", "Two", "Three", "Four"].map((t) => ({ key: t, title: `Old ${t}`, service: "radarr", size_gb: 8, score: 1, reason: "Seen it" })),
};
const SERIES = [
  { title: "Severance", year: 2022, status: "watching", rating: null, watched_episodes: 3, total_episodes: 19, last_watched_at: "2026-12-28T16:00:00Z", imdb_id: null, tmdb_id: null },
];
const STORAGE = {
  items: [{ id: "a".repeat(32), kind: "movie", title: "Big Film", year: 2001, size_bytes: 20 * MB, seasons: [], marked: false }],
  movies_bytes: 20 * MB,
  series_bytes: 0,
  disk: { total_bytes: 4000 * MB, used_bytes: 1000 * MB, free_bytes: 3000 * MB },
  as_of: "2026-12-29T03:00:00Z",
  stale: false,
};

const ok = (body: unknown): Handler => () => json(body);

function hub(extra: Record<string, Handler> = {}, guest = false) {
  return fakeHub({
    "/guest-mode": ok({ active: guest, reason: null, until: null }),
    "/media": ok(SHELVES),
    "/media/storage": ok(STORAGE),
    "/films": ok(FILMS),
    "/streaming/now": ok(STREAMING),
    "/series": ok(SERIES),
    "/contrarian": ok(PICK),
    "/shelf-trim": ok(TRIM),
    ...extra,
  });
}

const ALL = mediaCatalog.map((m) => m.id);
const show_ = (ids: string[], view: View = "full", always = false) => showSections(mediaCatalog, ids, { view, always });
const region = (name: string | RegExp) => screen.findByRole("region", { name });

async function type(box: HTMLElement, value: string) {
  fireEvent.change(box, { target: { value } });
  await settle();
}

async function click(element: HTMLElement) {
  fireEvent.click(element);
  await settle();
}

/** The Media page, and next to it the sections of the "home" page. */
async function withHome(home: string[], media = ["media-finder", "media-watchlist", "media-local-movies"]) {
  const doc = docOf({ media: media.map((s) => place(s)), home: home.map((s) => place(s, { placed: true })) }, catalog.map((m) => m.id));
  doc.pages.push({ id: "media", label: "Media", button: true, custom: false });
  const h = hub({ "/ui/layout": hubDoc(doc) });
  await renderWith(
    catalog,
    <>
      <MediaScreen />
      <div data-testid="home">
        <PageData needsToday={false}>
          <Area area="home" />
        </PageData>
      </div>
    </>,
  );
  for (let i = 0; i < 4; i++) await settle();
  return h;
}

describe("the finder and the rows", () => {
  it("filters stay on the Media page", async () => {
    await withHome(["media-watchlist", "media-local-movies"]);
    const home = within(screen.getByTestId("home"));
    await type(screen.getByRole("searchbox", { name: "Search media" }), "older");
    expect(screen.getByRole("region", { name: "Watchlist (1)" })).toBeInTheDocument();
    // The page's own rows are gone; those on home are as they were.
    expect(screen.getAllByRole("region", { name: "Local movies" })).toHaveLength(1);
    expect(home.getByRole("region", { name: "Local movies" })).toBeInTheDocument();
    expect(home.getByRole("region", { name: "Watchlist (2)" })).toBeInTheDocument();
  });

  it("works on its own on another page: results, and no rows depend on it", async () => {
    await withHome(["media-finder"], ["media-local-movies", "media-local-series"]);
    // No finder on the Media page: no type choice hides the series.
    expect(screen.getByRole("region", { name: "Local series" })).toBeInTheDocument();
    const home = within(screen.getByTestId("home"));
    await type(home.getByRole("searchbox", { name: "Search media" }), "evil");
    expect(home.getByRole("region", { name: "Now streaming" })).toBeInTheDocument();
    expect(home.getByRole("button", { name: "About this data" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Local movies" })).toBeInTheDocument();
  });

  it("searches the lists for nobody who may be a guest", async () => {
    const h = hub({}, true);
    await show_(["media-finder"]);
    await type(screen.getByRole("searchbox"), "older");
    expect(screen.getByText("Nothing matches these filters.")).toBeInTheDocument();
    for (const path of ["/films", "/streaming/now", "/series"]) expect(calls(h, path)).toBe(0);
  });
});

describe("loading", () => {
  it("asks once for all the sections, and again only after an hour", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"], now: new Date("2026-12-29T09:00:00Z") });
    const h = hub();
    await show_(["media-finder", "media-hero", "media-local-movies", "media-local-series", "media-watchlist", "media-watched", "media-year"]);
    expect(calls(h, "/media")).toBe(1);
    expect(calls(h, "/films")).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(MEDIA_POLL_MS - 1000));
    expect(calls(h, "/media")).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(calls(h, "/media")).toBe(2);
    expect(calls(h, "/films")).toBe(2);
  });

  it("loads only what the placed section needs", async () => {
    const h = hub();
    await show_(["media-watchlist"], "medium");
    expect(calls(h, "/films")).toBe(1);
    for (const path of ["/media", "/media/storage", "/series", "/streaming/now"]) expect(calls(h, path)).toBe(0);
  });
});

describe("the views", () => {
  it("draws every mini in at most three lines", async () => {
    hub();
    const { container } = await show_(ALL, "mini");
    const minis = [...container.querySelectorAll(".mini-section")];
    expect(minis).toHaveLength(ALL.length);
    for (const mini of minis) expect(mini.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
    const text = (name: string) => screen.getByRole("region", { name }).textContent;
    expect(text("Media search")).toContain("8 films and 1 series on the server");
    expect(text("Media search")).toContain("2 films on your watchlist");
    expect(text("Featured")).toContain("Film 7Film · 2023");
    expect(text("Local movies")).toContain("8 films on the serverNewest: Film 7");
    expect(text("Local series")).toContain("1 series on the serverNewest");
    expect(text("Series lists")).toContain("Watching: 1");
    expect(text("Now streaming")).toContain("1 film from your watchlistNewest: Evil Does Not Exist");
    expect(within(screen.getByRole("region", { name: "Now streaming" })).getByRole("button", { name: "About this data" })).toBeInTheDocument();
    expect(text("Watchlist")).toContain("2 filmsLast added: All We Imagine as Light");
    expect(text("Year in films")).toContain("1 film in 2026Average 4.50 of 5");
    expect(text("Recently watched")).toContain("Latest: The Zone of Interest★★★★½ · Sun 22 Nov");
    expect(text("Contrarian pick")).toContain("Stalker (1979)On your streaming services");
    expect(text("Leaving soon")).toContain("4 titles, 32.0 GB could be freedFirst: Old One");
    expect(text("Storage")).toContain("2.9 TB free of 3.9 TB");
    expect(screen.queryByRole("searchbox")).toBeNull();
  });

  it("shows the first few in medium, with a link, in the dark box", async () => {
    hub();
    const { container } = await show_(["media-local-movies", "media-leaving", "media-storage-view"], "medium");
    expect(within(await region("Local movies")).getAllByRole("button")).toHaveLength(6);
    expect(screen.getByRole("link", { name: "See all in Media" })).toHaveAttribute("href", "#/media");
    expect(screen.getByRole("link", { name: "See all 4 in Media storage" })).toHaveAttribute("href", "#/media/storage");
    expect(screen.queryByText("Old Four")).toBeNull();
    expect(screen.getByText("32.0 GB could be freed")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(container.querySelector(".slot .media-page.media-box")).not.toBeNull();
  });

  it("draws nothing when the hub fails", async () => {
    fakeHub({});
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show_(ALL.filter((id) => id !== "media-storage-view"), view);
      expect(container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });

  it("says so in the storage section when the sizes cannot be read", async () => {
    hub({ "/media/storage": () => json({}, 500) });
    await show_(["media-storage-view"], "mini");
    expect(screen.getByText("Could not load the sizes.")).toBeInTheDocument();
  });

  it("says out of date itself away from the Media page", async () => {
    hub({ "/media": ok({ ...SHELVES, stale: true }), "/films": ok({ ...FILMS, stale: true }) });
    await show_(["media-hero", "media-watchlist"], "medium");
    expect(screen.getByText("This data is out of date.")).toBeInTheDocument();
    expect(screen.getByText("Your film lists are out of date.")).toBeInTheDocument();
  });

  it("shows a guest no private section", async () => {
    const h = hub({}, true);
    const { container } = await show_(ALL.filter((id) => id !== "media-finder"));
    const slots = [...container.querySelectorAll(".slot")].map((s) => s.getAttribute("data-slot"));
    expect(slots).toEqual(["media-hero", "media-local-movies", "media-local-series", "media-storage-view"]);
    for (const path of ["/films", "/streaming/now", "/series", "/contrarian", "/shelf-trim"]) expect(calls(h, path)).toBe(0);
  });
});

describe("copies", () => {
  it("opens a film from any row, and 'added' holds in every copy", async () => {
    hub({ "POST /films/watchlist/add": ok({ status: "added" }) });
    await show_(["media-watchlist", "media-watchlist"], "medium");
    const rows = screen.getAllByRole("region", { name: "Watchlist (2)" });
    await click(within(rows[0]!).getByRole("button", { name: /Older Wish/ }));
    await click(screen.getByRole("button", { name: "Add to Radarr" }));
    expect(screen.getByText("Added to Radarr")).toBeInTheDocument();
    await click(screen.getByRole("button", { name: "Close" }));
    await click(within(rows[1]!).getByRole("button", { name: /Older Wish/ }));
    expect(screen.getByText("Added to Radarr")).toBeInTheDocument();
  });

  it("shares a verdict and a leaving decision, with the confirmation", async () => {
    const h = hub({
      "POST /contrarian/7/verdict": ok({}),
      "POST /shelf-trim/One/decision": ok({}),
    });
    await show_(["media-contrarian", "media-contrarian", "media-leaving", "media-leaving"]);
    await click(screen.getAllByRole("button", { name: "Loved it" })[0]!);
    expect(screen.getAllByText("Your verdict: loved it")).toHaveLength(2);
    await click(screen.getAllByRole("button", { name: "Remove" })[0]!);
    expect(calls(h, "/shelf-trim/One/decision")).toBe(0);
    await click(screen.getByRole("button", { name: "Yes, remove" }));
    expect(screen.queryByText("Old One")).toBeNull();
    expect(screen.getAllByText("24.0 GB could be freed")).toHaveLength(2);
  });

  it("shows a mark in both storage lists, from one request", async () => {
    const h = hub({ [`PUT /media/marks/${"a".repeat(32)}`]: () => new Response(null, { status: 204 }) });
    await show_(["media-storage-view", "media-storage-view"]);
    expect(calls(h, "/media/storage")).toBe(1);
    await click(screen.getAllByRole("checkbox", { name: "Mark Big Film for deletion" })[0]!);
    for (const box of screen.getAllByRole("checkbox", { name: "Mark Big Film for deletion" })) expect(box).toBeChecked();
    expect(screen.getAllByRole("button", { name: "Delete marked" })).toHaveLength(2);
  });

  it("has no fixed or repeated element ids", async () => {
    hub();
    const { container } = await show_([...ALL, ...ALL]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids).not.toContain("contrarian-title");
    expect(ids).not.toContain("shelf-trim-title");
  });
});

describe("the streaming notice and old data away from the Media page", () => {
  it("is carried by each row and dialog that says where to watch", async () => {
    hub();
    await show_(["media-watchlist", "media-contrarian"], "medium");
    expect(screen.getAllByRole("button", { name: "About this data" })).toHaveLength(2);
    await click(screen.getByRole("button", { name: /Older Wish/ }));
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "About this data" })).toBeInTheDocument();
  });

  it("is in the contrarian mini", async () => {
    hub();
    await show_(["media-contrarian"], "mini");
    expect(screen.getByRole("button", { name: "About this data" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Contrarian pick" })).toHaveAttribute("href", "#/x/media-contrarian");
  });

  it("says out of date in the minis, in three lines", async () => {
    hub({ "/media": ok({ ...SHELVES, stale: true }), "/films": ok({ ...FILMS, stale: true }) });
    const ids = ["media-hero", "media-local-movies", "media-local-series", "media-watchlist", "media-year", "media-watched"];
    const { container } = await show_(ids, "mini");
    expect(screen.getAllByText("Out of date")).toHaveLength(ids.length);
    for (const mini of container.querySelectorAll(".mini-section")) {
      expect(mini.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
    }
  });

  it("is said by a film or library row on the storage page", async () => {
    const doc = docOf(
      { "media-storage": [place("media-local-movies"), place("media-watchlist")] },
      catalog.map((m) => m.id),
    );
    doc.pages.push({ id: "media-storage", label: "Media storage", button: false, custom: false });
    hub({ "/media": ok({ ...SHELVES, stale: true }), "/films": ok({ ...FILMS, stale: true }), "/ui/layout": hubDoc(doc) });
    await renderWith(catalog, <MediaScreen view="storage" />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByText("This data is out of date.")).toBeInTheDocument();
    expect(screen.getByText("Your film lists are out of date.")).toBeInTheDocument();
  });
});

describe("a mark on its way", () => {
  it("is not unticked by a poll answered before the hub had it", async () => {
    let done: (() => void) | undefined;
    const h = hub({
      [`PUT /media/marks/${"a".repeat(32)}`]: () =>
        new Promise<Response>((resolve) => (done = () => resolve(new Response(null, { status: 204 })))),
    });
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    await show_(["media-storage-view"]);
    const box = () => screen.getByRole("checkbox", { name: "Mark Big Film for deletion" });
    await click(box());
    // The hub has not stored the mark: every answer still says unmarked.
    await act(() => vi.advanceTimersByTimeAsync(MEDIA_POLL_MS));
    await settle();
    expect(box()).toBeChecked();
    expect(calls(h, "/media/storage")).toBe(1);
    await act(async () => done?.());
    await act(() => vi.advanceTimersByTimeAsync(MEDIA_POLL_MS));
    expect(calls(h, "/media/storage")).toBe(2);
  });

  it("does not leave the page blank for one who left and came back", async () => {
    let done: (() => void) | undefined;
    const h = hub({
      [`PUT /media/marks/${"a".repeat(32)}`]: () =>
        new Promise<Response>((resolve) => (done = () => resolve(new Response(null, { status: 204 })))),
    });
    const first = await show_(["media-storage-view"]);
    await click(screen.getByRole("checkbox", { name: "Mark Big Film for deletion" }));
    first.unmount();
    await show_(["media-storage-view"]);
    expect(calls(h, "/media/storage")).toBe(1);
    await act(async () => done?.());
    await settle();
    expect(calls(h, "/media/storage")).toBe(2);
    expect(screen.getByRole("checkbox", { name: "Mark Big Film for deletion" })).toBeInTheDocument();
  });
});

describe("dialogs", () => {
  /** The app, with the watchlist in the front page's main column. */
  async function home(section: string) {
    const doc = docOf({ "front:main": [place(section, { placed: true })] }, catalog.map((m) => m.id));
    hub({ "/ui/layout": hubDoc(doc) });
    window.location.hash = "#/";
    render(<App />);
    for (let i = 0; i < 6; i++) await settle();
  }

  async function go(hash: string) {
    await act(async () => {
      window.location.hash = hash;
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    await settle();
  }

  it("closes on Escape from a row on home, stays there and gives the focus back", async () => {
    await home("media-watchlist");
    const tile = screen.getByRole("button", { name: /Older Wish/ });
    tile.focus();
    await click(tile);
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(tile).toHaveFocus();
    expect(window.location.hash).toBe("#/");
  });

  it("closes when the page changes", async () => {
    await home("media-watchlist");
    await click(screen.getByRole("button", { name: /Older Wish/ }));
    await go("#/t/me");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector(".media-portal")).toBeNull();
  });

  it.each([
    ["turns on", ok({ active: true, reason: null, until: null })],
    ["cannot be told", () => json({}, 500)],
  ])("closes a film opened from the finder when guest mode %s", async (_, guest) => {
    let answer: Handler = ok({ active: false, reason: null, until: null });
    hub({ "/guest-mode": (url, init) => answer(url, init) });
    await show_(["media-finder"]);
    await type(screen.getByRole("searchbox"), "older");
    await click(screen.getByRole("button", { name: /Older Wish/ }));
    expect(screen.getByRole("dialog", { name: "Older Wish" })).toBeInTheDocument();
    answer = guest;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText("Older Wish")).toBeNull();
  });
});

describe("the two pages", () => {
  async function open() {
    const h = hub();
    window.location.hash = "#/media";
    await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    return h;
  }

  it("keeps the search through a look at Storage, without loading the library again", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-29T09:00:00Z") });
    const h = hub();
    const view = await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByRole("heading", { level: 1, name: "Media" })).toBeInTheDocument();
    await type(screen.getByRole("searchbox", { name: "Search media" }), "film 3");
    const again = async (page?: "storage") => {
      view.rerender(
        <LayoutProvider catalog={catalog}>
          <MediaScreen view={page} />
        </LayoutProvider>,
      );
      for (let i = 0; i < 4; i++) await settle();
    };
    await again("storage");
    expect(screen.getByRole("heading", { level: 1, name: "Media" })).toBeInTheDocument();
    expect(screen.getByText("Updated 1 h ago")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Leaving soon" })).toBeInTheDocument();
    await again();
    expect(screen.getByRole("searchbox", { name: "Search media" })).toHaveValue("film 3");
    expect(calls(h, "/media")).toBe(1);
    expect(calls(h, "/films")).toBe(1);
  });

  it("links the two buttons to the two addresses", async () => {
    await open();
    await click(screen.getByRole("button", { name: "Storage" }));
    expect(window.location.hash).toBe("#/media/storage");
    await click(screen.getByRole("button", { name: "Browse" }));
    expect(window.location.hash).toBe("#/media");
  });

  it("says the film lists are out of date directly above the first film row", async () => {
    const STALE = "Your film lists are out of date.";
    hub({ "/films": ok({ ...FILMS, stale: true }) });
    await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    const slot = (id: string) => document.querySelector(`[data-slot="${id}"]`)!;
    expect(screen.getAllByText(STALE)).toHaveLength(1);
    expect(slot("media-streaming")).toHaveTextContent(STALE);
  });

  it("says it above the watchlist when nothing newly streams", async () => {
    hub({ "/films": ok({ ...FILMS, stale: true }), "/streaming/now": ok({ ...STREAMING, films: [] }) });
    await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getAllByText("Your film lists are out of date.")).toHaveLength(1);
    expect(document.querySelector('[data-slot="media-watchlist"]')).toHaveTextContent("Your film lists are out of date.");
    // The notice moves with the data: now the watchlist is the row that carries it.
    expect(screen.getAllByRole("button", { name: "About this data" })).toHaveLength(1);
    expect(document.querySelector('[data-slot="media-watchlist"] .info-note')).not.toBeNull();
  });

  it("credits the streaming data once on the page", async () => {
    await open();
    expect(screen.getAllByRole("button", { name: "About this data" })).toHaveLength(1);
    expect(document.querySelector('[data-slot="media-streaming"] .info-note')).not.toBeNull();
    await type(screen.getByRole("searchbox", { name: "Search media" }), "older");
    await click(screen.getByRole("button", { name: "About this data" }));
    expect(screen.getByText(/not endorsed, certified/)).toBeInTheDocument();
  });

  it("says the film lists are out of date only among the film rows", async () => {
    hub({ "/films": ok({ ...FILMS, stale: true }) });
    await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getAllByText("Your film lists are out of date.")).toHaveLength(1);
    await click(screen.getByRole("button", { name: "Series" }));
    expect(screen.queryByText("Your film lists are out of date.")).toBeNull();
  });

  it("says which lists could not be loaded", async () => {
    hub({ "/films": () => json({}, 500), "/series": () => json({}, 500) });
    await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByText("Could not load your film lists")).toBeInTheDocument();
    expect(screen.getByText("Could not load your series lists")).toBeInTheDocument();
  });

  it("draws nothing for a hidden row, also with Always show", async () => {
    const doc = docOf({ media: [place("media-finder"), place("media-local-movies", { always: true })] }, catalog.map((m) => m.id));
    doc.pages.push({ id: "media", label: "Media", button: true, custom: false });
    hub({ "/ui/layout": hubDoc(doc) });
    await renderWith(catalog, <MediaScreen />);
    for (let i = 0; i < 4; i++) await settle();
    await click(screen.getByRole("button", { name: "Series" }));
    expect(screen.queryByRole("region", { name: "Local movies" })).toBeNull();
    expect(screen.queryByText("Nothing right now")).toBeNull();
  });
});
