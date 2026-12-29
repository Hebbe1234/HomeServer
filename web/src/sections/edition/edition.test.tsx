import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Edition } from "../../api/edition";
import { showSections } from "../showSections";
import { calls, fakeHub, json } from "../testHub";
import type { View } from "../types";
import { editionCatalog } from "./catalog";
import { EditionNotice } from "./EditionNotice";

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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = (view: View = "full", always = false) =>
  showSections(editionCatalog, ["edition-stories"], { view, always, notice: <EditionNotice /> });

const serve = (status: number, body: unknown, guest = false) =>
  fakeHub({
    "/guest-mode": () => json({ active: guest, reason: null, until: null }),
    "/edition": () => json(body, status),
  });
const built = (extra: Partial<Edition> = {}) => ({ available: true, built_at: "2026-12-05T05:30:00Z", ...EDITION, ...extra });
const item = (title: string, link: string, outlet: string) => ({ title, link, outlet, published_at: "2026-12-01T08:00:00Z" });

describe("the edition section", () => {
  it("lists stories, a save link per story and ends with the closing line", async () => {
    serve(200, built());
    await show();
    expect(screen.getByText("Bridge opens")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Slow Saturday" })).toBeInTheDocument();
    const save = screen.getByRole("link", { name: "Save to read later: Bridge opens today" });
    expect(save).toHaveAttribute("href", expect.stringContaining("https://www.instapaper.com/edit?url=https%3A%2F%2Fexample.com%2Fa%3Fx%3D1%26y%3D2"));
    expect(screen.getByText("That is the paper. You are done until tomorrow.")).toBeInTheDocument();
  });

  it("says the headline once, as the link", async () => {
    serve(200, built({ stories: [{ ...EDITION.stories[0]!, headline: "Bridge opens today", items: [item("Bridge opens today", "https://example.com/a", "DR")] }] }));
    await show();
    expect(screen.getByRole("link", { name: "Bridge opens today" })).toHaveAttribute("href", "https://example.com/a");
    expect(screen.getAllByText("Bridge opens today")).toHaveLength(1);
  });

  it("lists other coverage only when it says something else", async () => {
    serve(
      200,
      built({
        stories: [
          {
            ...EDITION.stories[0]!,
            headline: "Bridge opens today",
            items: [item("Bridge opens today", "https://example.com/a", "DR"), item("Queues as the new bridge opens", "https://example.com/b", "Nordjyske")],
          },
        ],
      }),
    );
    await show();
    expect(screen.getByRole("link", { name: "Queues as the new bridge opens" })).toHaveAttribute("href", "https://example.com/b");
    expect(screen.getAllByRole("link", { name: "Bridge opens today" })).toHaveLength(1);
  });

  it("draws the mini view with the title, the count and the first headline", async () => {
    serve(200, built());
    await show("mini");
    const region = screen.getByRole("region", { name: "The Edition" });
    expect(region).toHaveTextContent("Slow Saturday");
    expect(region).toHaveTextContent("1 story");
    expect(region).toHaveTextContent("Bridge opens");
  });

  it("draws the medium view as the full one", async () => {
    serve(200, built());
    await show("medium");
    expect(screen.getByText("That is the paper. You are done until tomorrow.")).toBeInTheDocument();
  });

  it("shows a quiet empty state when it is disabled or not built yet", async () => {
    serve(404, { detail: "the edition is not enabled" });
    const { container } = await show();
    expect(screen.getByText(/No edition today/)).toBeInTheDocument();
    expect(container.querySelector(".slot")).toBeNull();
    cleanup();
    serve(200, { available: false, message: "not built" });
    await show();
    expect(screen.getByText(/No edition today/)).toBeInTheDocument();
  });

  it("shows the error state when the hub fails, in every view", async () => {
    serve(500, {});
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(view);
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach The Edition");
      expect(container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });

  it("asks the hub once, and is public", async () => {
    const hub = serve(200, built(), true);
    await show();
    expect(calls(hub, "/edition")).toBe(1);
    expect(screen.getByText("Bridge opens")).toBeInTheDocument();
  });

  it("can be drawn twice without a repeated id", async () => {
    serve(200, built());
    const { container } = await showSections(editionCatalog, ["edition-stories", "edition-stories"]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
