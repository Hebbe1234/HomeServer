import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Books } from "../../api/books";
import { stars } from "../../format";
import { showSections } from "../showSections";
import { calls, fakeHub, json } from "../testHub";
import type { View } from "../types";
import { BooksNotice } from "./BooksNotice";
import { booksCatalog } from "./catalog";

function data(extra: Partial<Books> = {}): Books {
  return {
    currently_reading: [{ title: "Reading Now", authors: ["A. Author", "B. Writer"], rating: null, finished: null }],
    recently_finished: [
      { title: "Done Book", authors: ["C. Pen"], rating: 4.5, finished: "2026-12-01" },
      { title: "Bare Book", authors: [], rating: null, finished: null },
    ],
    average_rating: 4.5,
    as_of: new Date().toISOString(),
    ...extra,
  };
}

const BOTH = ["books-reading", "books-finished"];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = (ids: string[], view: View = "full", always = false) =>
  showSections(booksCatalog, ids, { view, always, notice: <BooksNotice /> });

const hubWith = (books: Books | null | "down", guest = false) =>
  fakeHub({
    "/guest-mode": () => json({ active: guest, reason: null, until: null }),
    "/books": () => (books === "down" ? json({}, 500) : books === null ? json({ detail: "none" }, 404) : json(books)),
  });

describe("the books sections", () => {
  it("renders currently reading and finished with authors, date and stars", async () => {
    hubWith(data());
    await show(BOTH);
    expect(screen.getByRole("heading", { name: "Currently reading" })).toBeInTheDocument();
    expect(screen.getByText("Reading Now")).toBeInTheDocument();
    expect(screen.getByText("A. Author, B. Writer")).toBeInTheDocument();
    expect(screen.getByText("Done Book")).toBeInTheDocument();
    expect(screen.getByText(stars(4.5))).toBeInTheDocument();
    expect(screen.getByText(/2 books finished in the last year, average 4.50 of 5/)).toBeInTheDocument();
    expect(screen.getByText(/^Updated .* ago$/)).toBeInTheDocument();
  });

  it("omits stars and author text when missing", async () => {
    hubWith(data());
    await show(BOTH);
    expect(screen.getByText("Bare Book").closest("li")!.textContent).toBe("Bare Book");
  });

  it("leaves out an empty list, and keeps the summary with the other", async () => {
    hubWith(data({ currently_reading: [] }));
    await show(BOTH);
    expect(screen.queryByRole("heading", { name: "Currently reading" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Finished" })).toBeInTheDocument();
    expect(screen.getAllByText(/books finished in the last year/)).toHaveLength(1);
  });

  it("shows one entry when the same title and authors repeat", async () => {
    const dup = { title: "Twin", authors: ["X"], rating: null, finished: "2026-11-01" };
    hubWith(data({ recently_finished: [dup, { ...dup }] }));
    await show(BOTH);
    expect(screen.getAllByText("Twin")).toHaveLength(1);
    expect(screen.getByText(/1 book finished in the last year/)).toBeInTheDocument();
  });

  it("asks the hub once for both sections", async () => {
    const hub = hubWith(data());
    await show(BOTH);
    expect(calls(hub, "/books")).toBe(1);
  });

  it("says nothing is imported on 404, and draws no section", async () => {
    hubWith(null);
    const { container } = await show(BOTH);
    expect(screen.getByText("No books imported yet")).toBeInTheDocument();
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("shows the error state when the hub fails, in every view", async () => {
    hubWith("down");
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(BOTH, view);
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Books");
      expect(container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });
});

describe("the views", () => {
  it("draws the mini views in a few lines", async () => {
    hubWith(data());
    await show(BOTH, "mini");
    expect(screen.getByRole("region", { name: "Reading now" })).toHaveTextContent("Reading Now");
    expect(screen.getByRole("region", { name: "Books finished" })).toHaveTextContent("2 books finished in the last year, average 4.50 of 5");
  });

  it("counts the rest in the mini view of a long reading list", async () => {
    const many = ["One", "Two", "Three", "Four"].map((title) => ({ title, authors: [], rating: null, finished: null }));
    hubWith(data({ currently_reading: many }));
    await show(["books-reading"], "mini");
    expect(screen.getByText("and 2 more")).toBeInTheDocument();
  });

  it("draws the medium view as the full one", async () => {
    hubWith(data());
    await show(BOTH, "medium");
    expect(screen.getByRole("heading", { name: "Finished" })).toBeInTheDocument();
  });

  it("draws nothing for an empty list, and a heading when always shown", async () => {
    hubWith(data({ currently_reading: [] }));
    const { container } = await show(["books-reading"]);
    expect(container.querySelector(".slot")).toBeNull();
    cleanup();
    hubWith(data({ currently_reading: [] }));
    await show(["books-reading"], "full", true);
    expect(screen.getByRole("heading", { name: "Currently reading" })).toBeInTheDocument();
  });

  it("is private: a guest sees none of it", async () => {
    hubWith(data(), true);
    const { container } = await show(BOTH);
    expect(container.querySelector(".slot")).toBeNull();
    expect(screen.queryByText("Reading Now")).toBeNull();
  });

  it("can be drawn twice without a repeated id", async () => {
    hubWith(data());
    const { container } = await show([...BOTH, ...BOTH]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
