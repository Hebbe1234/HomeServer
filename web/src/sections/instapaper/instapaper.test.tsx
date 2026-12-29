import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ReadingItem, ReadingList } from "../../api/readingList";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { instapaperCatalog } from "./catalog";
import { InstapaperList } from "./InstapaperListSection";
import { InstapaperNotice } from "./InstapaperNotice";
import { instapaperBadgeCount } from "./useReadingList";
import { copiesSummary } from "./words";

const NOW = new Date("2026-11-25T12:00:00Z");

function item(extra: Partial<ReadingItem> & { id: string }): ReadingItem {
  return {
    title: `T${extra.id}`,
    url: `https://www.example.com/${extra.id}`,
    domain: "example.com",
    saved_at: "2026-11-20T12:00:00Z",
    progress: 0,
    liked: false,
    archived: false,
    offline: false,
    tags: [],
    folder: "unread",
    ...extra,
  };
}

function list(extra: Partial<ReadingList> = {}): ReadingList {
  return {
    folders: [
      { slug: "unread", title: "Unread", count: 3, unread: 3 },
      { slug: "later", title: "Later", count: 1, unread: 1 },
      { slug: "archive", title: "Archive", count: 1, unread: 0 },
    ],
    items: [
      item({ id: "a", saved_at: "2026-11-24T12:00:00Z", liked: true }),
      item({ id: "b", saved_at: "2026-11-10T12:00:00Z", progress: 0.4 }),
      item({ id: "c", saved_at: "2026-11-15T12:00:00Z" }),
      item({ id: "d", saved_at: "2026-11-01T12:00:00Z", folder: "later" }),
      item({ id: "e", saved_at: "2026-10-01T12:00:00Z", folder: "archive", archived: true }),
    ],
    unread_total: 4,
    oldest_unread: "2026-11-01T12:00:00Z",
    as_of: "2026-11-25T11:50:00Z",
    stale: false,
    copies: { saved: 0, total: 0, rescued: 0 },
    rescued: [],
    ...extra,
  };
}


afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ALL = instapaperCatalog.map((m) => m.id);

async function show(ids: string[] = ALL, view: View = "full", always = false) {
  const result = await renderWith(
    instapaperCatalog,
    <PageData needsToday={false}>
      <InstapaperNotice />
      {ids.map((id, i) => (
        <SectionHost key={`${id}-${i}`} meta={instapaperCatalog.find((m) => m.id === id)!} view={view} always={always} />
      ))}
    </PageData>,
  );
  await settle();
  await settle();
  return result;
}

function serve(body: unknown, status = 200) {
  return fakeHub({ "/reading-list": () => json(body, status) });
}

function titles(region: HTMLElement): (string | null | undefined)[] {
  return within(region).getAllByRole("listitem").map((i) => i.querySelector("h3")?.textContent);
}

describe("InstapaperList", () => {
  it("shows counts and groups items by folder, newest first", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    expect(screen.getByText("4 unread, Unread 3, Later 1, Archive 1")).toBeInTheDocument();
    const unread = screen.getByRole("region", { name: "Unread" });
    expect(titles(unread)).toEqual(["★Ta", "Tc", "Tb"]);
    expect(screen.getByRole("region", { name: "Later" })).toHaveTextContent("Td");
    expect(screen.getByRole("region", { name: "Archive" })).toHaveTextContent("Te");
  });

  it("shows domain, age, star and progress", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    const rows = within(screen.getByRole("region", { name: "Unread" })).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("example.com, saved 1 day ago");
    expect(within(rows[0] as HTMLElement).getByRole("img", { name: "Liked" })).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    expect(within(rows[0] as HTMLElement).queryByRole("progressbar")).toBeNull();
  });

  it("opens articles in a new tab", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    const link = screen.getByRole("link", { name: "Tc" });
    expect(link).toHaveAttribute("href", "https://www.example.com/c");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener");
  });

  it("filters by folder with chips", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    fireEvent.click(screen.getByRole("button", { name: "Later (1)" }));
    expect(screen.queryByRole("region", { name: "Unread" })).toBeNull();
    expect(screen.getByRole("region", { name: "Later" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Later (1)" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    expect(screen.getByRole("region", { name: "Unread" })).toBeInTheDocument();
  });

  it("toggles the sort order", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    fireEvent.click(screen.getByRole("button", { name: /Sort: Newest first/ }));
    expect(titles(screen.getByRole("region", { name: "Unread" }))).toEqual(["Tb", "Tc", "★Ta"]);
    expect(screen.getByRole("button", { name: /Sort: Oldest first/ })).toBeInTheDocument();
  });

  it("highlights the oldest unread item, ignoring archived ones", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    const marked = screen.getAllByText("Oldest unread");
    expect(marked).toHaveLength(1);
    expect(marked[0]?.closest("li")).toHaveTextContent("Td");
  });

  it("picks a random unread item only", () => {
    const view = (r: number) => <InstapaperList data={{ list: list(), now: NOW }} random={() => r} />;
    const { unmount } = render(view(0.99));
    fireEvent.click(screen.getByRole("button", { name: "Pick one for me" }));
    // unread items in display order: a, c, b, d (archive excluded)
    expect(screen.getByText("Picked for you").closest("li")).toHaveTextContent("Td");
    unmount();
    render(view(0));
    fireEvent.click(screen.getByRole("button", { name: "Pick one for me" }));
    expect(screen.getByText("Picked for you").closest("li")).toHaveTextContent("Ta");
  });

  it("disables picking when nothing is unread", () => {
    const l = list({ items: [item({ id: "e", folder: "archive", archived: true })], unread_total: 0 });
    render(<InstapaperList data={{ list: l, now: NOW }} />);
    expect(screen.getByRole("button", { name: "Pick one for me" })).toBeDisabled();
  });

  it("shows the stale banner", () => {
    render(<InstapaperList data={{ list: list({ stale: true }), now: NOW }} />);
    expect(screen.getByRole("status")).toHaveTextContent("out of date");
  });

  it("has no badge count before the page has loaded", () => {
    expect(instapaperBadgeCount()).toBeNull();
  });
});

describe("offline copies", () => {
  it("formats the counter", () => {
    expect(copiesSummary({ saved: 412, total: 415, rescued: 3 })).toBe("412 of 415 saved, 3 gone since you saved them");
    expect(copiesSummary({ saved: 2, total: 2, rescued: 0 })).toBe("2 of 2 saved");
    expect(copiesSummary({ saved: 0, total: 0, rescued: 0 })).toBeNull();
  });

  it("shows the counter and an offline link only for saved items", () => {
    const l = list({
      copies: { saved: 1, total: 5, rescued: 0 },
      items: [item({ id: "a", offline: true }), item({ id: "b" })],
    });
    render(<InstapaperList data={{ list: l, now: NOW }} />);
    expect(screen.getByText("1 of 5 saved")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "offline copy" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/instapaper/a/offline?format=html");
    expect(screen.getByRole("link", { name: "Text of Ta" })).toHaveAttribute("href", "/instapaper/a/offline");
  });

  it("lists rescued articles with their offline link", async () => {
    const l = list({
      copies: { saved: 2, total: 6, rescued: 1 },
      rescued: [item({ id: "z", title: "Dead one", offline: true })],
    });
    serve(l);
    await show();
    expect(screen.getByText("2 of 6 saved, 1 gone since you saved them")).toBeInTheDocument();
    const rescued = screen.getByRole("region", { name: "Rescued" });
    expect(rescued).toHaveTextContent("Dead one");
    expect(within(rescued).getByRole("link", { name: "offline copy" })).toHaveAttribute(
      "href",
      "/instapaper/z/offline?format=html",
    );
  });

  it("hides the rescued section when nothing was rescued", () => {
    render(<InstapaperList data={{ list: list(), now: NOW }} />);
    expect(screen.queryByRole("region", { name: "Rescued" })).toBeNull();
  });
});

describe("the Instapaper sections", () => {
  it("draws the list and the rescued section in all three views", async () => {
    const l = list({ rescued: [item({ id: "z", title: "Dead one", offline: true })], copies: { saved: 1, total: 2, rescued: 1 } });
    for (const view of ["mini", "medium", "full"] as const) {
      serve(l);
      await show(ALL, view);
      if (view === "mini") {
        expect(screen.getByRole("region", { name: "Instapaper" })).toHaveTextContent("4 unread");
        expect(screen.getByRole("region", { name: "Instapaper" })).toHaveTextContent("Oldest: Td");
        expect(screen.getByRole("region", { name: "Rescued articles" })).toHaveTextContent("1 gone from Instapaper");
        for (const region of screen.getAllByRole("region")) {
          expect(region.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
        }
      } else {
        expect(screen.getByRole("region", { name: "Unread" })).toBeInTheDocument();
        expect(screen.getByRole("region", { name: "Rescued" })).toHaveTextContent("Dead one");
      }
      cleanup();
    }
  });

  it("asks the hub once for the list, however many sections read it", async () => {
    const hub = serve(list());
    await show();
    expect(calls(hub, "/reading-list")).toBe(1);
  });

  it("draws nothing without articles, and the page says so", async () => {
    serve(list({ folders: [], items: [], unread_total: 0, as_of: null }));
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(ALL, view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByText("Nothing saved in Instapaper.")).toBeInTheDocument();
      cleanup();
    }
  });

  it("draws nothing and the page says so when the hub fails", async () => {
    serve({}, 500);
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(ALL, view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Instapaper");
      cleanup();
    }
  });

  it("leaves the rescued section out when nothing was rescued", async () => {
    serve(list());
    await show();
    expect(screen.queryByRole("region", { name: "Rescued" })).toBeNull();
  });

  it("is private, and on the Instapaper page", () => {
    expect(instapaperCatalog.every((m) => m.private && m.area === "instapaper")).toBe(true);
  });

  it("counts the unread items for the badge once loaded", async () => {
    serve(list());
    await show();
    expect(instapaperBadgeCount()).toBe(4);
  });

  it("has no fixed element ids", async () => {
    serve(list({ rescued: [item({ id: "z", title: "Dead one" })] }));
    const { container } = await show([...ALL, "instapaper-list", "instapaper-rescued"]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids.some((id) => id.startsWith("ip-"))).toBe(false);
  });
});
