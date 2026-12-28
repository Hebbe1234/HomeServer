import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Edition } from "../api/edition";
import { EditionCard } from "../components/EditionCard";
import EditionPage from "./EditionPage";

const EDITION: Edition = {
  date: "2026-12-05",
  title: "Slow Saturday",
  weekend: true,
  closing: "That is the paper. You are done until tomorrow.",
  stories: [
    {
      headline: "Bridge opens",
      outlets: ["DR", "Nordjyske"],
      local: true,
      items: [{ title: "Bridge opens today", link: "https://example.com/a?x=1&y=2", outlet: "DR", published_at: "2026-12-01T08:00:00Z" }],
    },
  ],
};

function answer(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status }))));
}

afterEach(() => vi.unstubAllGlobals());

describe("EditionPage", () => {
  it("lists stories, a save link per story and ends with the closing line", async () => {
    answer(200, { available: true, built_at: "2026-12-05T05:30:00Z", ...EDITION });
    render(<EditionPage />);
    expect(await screen.findByText("Bridge opens")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Slow Saturday" })).toBeInTheDocument();
    const save = screen.getByRole("link", { name: "Save to read later: Bridge opens today" });
    expect(save).toHaveAttribute("href", expect.stringContaining("https://www.instapaper.com/edit?url=https%3A%2F%2Fexample.com%2Fa%3Fx%3D1%26y%3D2"));
    expect(screen.getByText("That is the paper. You are done until tomorrow.")).toBeInTheDocument();
  });

  it("shows a quiet empty state when the edition is disabled", async () => {
    answer(404, { detail: "the edition is not enabled" });
    render(<EditionPage />);
    expect(await screen.findByText(/No edition today/)).toBeInTheDocument();
  });

  it("shows the empty state when it is not built yet", async () => {
    answer(200, { available: false, message: "not built" });
    render(<EditionPage />);
    expect(await screen.findByText(/No edition today/)).toBeInTheDocument();
  });
});

describe("a story in The Edition", () => {
  const story = (items: Edition["stories"][number]["items"]) => ({
    available: true,
    built_at: "2026-12-05T05:30:00Z",
    ...EDITION,
    stories: [{ ...EDITION.stories[0]!, headline: "Bridge opens today", items }],
  });
  const item = (title: string, link: string, outlet: string) => ({ title, link, outlet, published_at: "2026-12-01T08:00:00Z" });

  it("says the headline once, as the link", async () => {
    answer(200, story([item("Bridge opens today", "https://example.com/a", "DR")]));
    render(<EditionPage />);
    const link = await screen.findByRole("link", { name: "Bridge opens today" });
    expect(link).toHaveAttribute("href", "https://example.com/a");
    expect(screen.getAllByText("Bridge opens today")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Save to read later: Bridge opens today" })).toBeInTheDocument();
  });

  it("lists other coverage only when it says something else", async () => {
    answer(
      200,
      story([
        item("Bridge opens today", "https://example.com/a", "DR"),
        item("Queues as the new bridge opens", "https://example.com/b", "Nordjyske"),
      ]),
    );
    render(<EditionPage />);
    expect(await screen.findByRole("link", { name: "Queues as the new bridge opens" })).toHaveAttribute("href", "https://example.com/b");
    expect(screen.getAllByRole("link", { name: "Bridge opens today" })).toHaveLength(1);
  });
});

describe("EditionCard", () => {
  it("links to the page with the story count", () => {
    render(<EditionCard edition={EDITION} />);
    expect(screen.getByRole("link", { name: "Slow Saturday" })).toHaveAttribute("href", "#/edition");
    expect(screen.getByText("1 story")).toBeInTheDocument();
  });

  it("is absent without an edition", () => {
    const { container } = render(<EditionCard edition={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
