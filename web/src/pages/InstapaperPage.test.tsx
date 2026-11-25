import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ReadingItem, ReadingList } from "../api/readingList";
import { InstapaperView, instapaperBadgeCount } from "./InstapaperPage";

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
    ...extra,
  };
}

function titles(region: HTMLElement): (string | null | undefined)[] {
  return within(region).getAllByRole("listitem").map((i) => i.querySelector("h3")?.textContent);
}

describe("InstapaperView", () => {
  it("shows counts and groups items by folder, newest first", () => {
    render(<InstapaperView list={list()} now={NOW} />);
    expect(screen.getByText("4 unread, Unread 3, Later 1, Archive 1")).toBeInTheDocument();
    const unread = screen.getByRole("region", { name: "Unread" });
    expect(titles(unread)).toEqual(["★Ta", "Tc", "Tb"]);
    expect(screen.getByRole("region", { name: "Later" })).toHaveTextContent("Td");
    expect(screen.getByRole("region", { name: "Archive" })).toHaveTextContent("Te");
  });

  it("shows domain, age, star and progress", () => {
    render(<InstapaperView list={list()} now={NOW} />);
    const rows = within(screen.getByRole("region", { name: "Unread" })).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("example.com, saved 1 day ago");
    expect(within(rows[0] as HTMLElement).getByRole("img", { name: "Liked" })).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    expect(within(rows[0] as HTMLElement).queryByRole("progressbar")).toBeNull();
  });

  it("opens articles in a new tab", () => {
    render(<InstapaperView list={list()} now={NOW} />);
    const link = screen.getByRole("link", { name: "Tc" });
    expect(link).toHaveAttribute("href", "https://www.example.com/c");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener");
  });

  it("filters by folder with chips", () => {
    render(<InstapaperView list={list()} now={NOW} />);
    fireEvent.click(screen.getByRole("button", { name: "Later (1)" }));
    expect(screen.queryByRole("region", { name: "Unread" })).toBeNull();
    expect(screen.getByRole("region", { name: "Later" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Later (1)" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    expect(screen.getByRole("region", { name: "Unread" })).toBeInTheDocument();
  });

  it("toggles the sort order", () => {
    render(<InstapaperView list={list()} now={NOW} />);
    fireEvent.click(screen.getByRole("button", { name: /Sort: Newest first/ }));
    expect(titles(screen.getByRole("region", { name: "Unread" }))).toEqual(["Tb", "Tc", "★Ta"]);
    expect(screen.getByRole("button", { name: /Sort: Oldest first/ })).toBeInTheDocument();
  });

  it("highlights the oldest unread item, ignoring archived ones", () => {
    render(<InstapaperView list={list()} now={NOW} />);
    const marked = screen.getAllByText("Oldest unread");
    expect(marked).toHaveLength(1);
    expect(marked[0]?.closest("li")).toHaveTextContent("Td");
  });

  it("picks a random unread item only", () => {
    const view = (r: number) => <InstapaperView list={list()} now={NOW} random={() => r} />;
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
    render(<InstapaperView list={l} now={NOW} />);
    expect(screen.getByRole("button", { name: "Pick one for me" })).toBeDisabled();
  });

  it("shows the empty state", () => {
    render(<InstapaperView list={list({ folders: [], items: [], unread_total: 0, as_of: null })} now={NOW} />);
    expect(screen.getByText("Nothing saved in Instapaper.")).toBeInTheDocument();
  });

  it("shows the stale banner", () => {
    render(<InstapaperView list={list({ stale: true })} now={NOW} />);
    expect(screen.getByRole("status")).toHaveTextContent("out of date");
  });

  it("has no badge count before the page has loaded", () => {
    expect(instapaperBadgeCount()).toBeNull();
  });
});
