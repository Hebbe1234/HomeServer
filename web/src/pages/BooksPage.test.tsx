import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Books } from "../api/books";
import { BooksPage, BooksView } from "./BooksPage";
import { stars } from "./FilmsPage";

const NOW = new Date("2026-12-25T12:00:00");

function data(extra: Partial<Books> = {}): Books {
  return {
    currently_reading: [{ title: "Reading Now", authors: ["A. Author", "B. Writer"], rating: null, finished: null }],
    recently_finished: [
      { title: "Done Book", authors: ["C. Pen"], rating: 4.5, finished: "2026-12-01" },
      { title: "Bare Book", authors: [], rating: null, finished: null },
    ],
    average_rating: 4.5,
    as_of: "2026-12-25T11:50:00Z",
    ...extra,
  };
}

afterEach(() => vi.restoreAllMocks());

describe("BooksView", () => {
  it("renders currently reading and finished with authors, date and stars", () => {
    render(<BooksView books={data()} now={NOW} />);
    expect(screen.getByRole("heading", { name: "Currently reading" })).toBeInTheDocument();
    expect(screen.getByText("Reading Now")).toBeInTheDocument();
    expect(screen.getByText("A. Author, B. Writer")).toBeInTheDocument();
    expect(screen.getByText("Done Book")).toBeInTheDocument();
    expect(screen.getByText(stars(4.5))).toBeInTheDocument();
    expect(screen.getByText(/2 books finished in the last year, average 4.50 of 5/)).toBeInTheDocument();
  });

  it("omits stars and author text when missing", () => {
    render(<BooksView books={data()} now={NOW} />);
    const bare = screen.getByText("Bare Book").closest("li")!;
    expect(bare.textContent).toBe("Bare Book");
  });

  it("hides an empty section", () => {
    render(<BooksView books={data({ currently_reading: [] })} now={NOW} />);
    expect(screen.queryByRole("heading", { name: "Currently reading" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Finished" })).toBeInTheDocument();
  });

  it("shows one entry when the same title and authors repeat", () => {
    const dup = { title: "Twin", authors: ["X"], rating: null, finished: "2026-11-01" };
    render(<BooksView books={data({ recently_finished: [dup, { ...dup }] })} now={NOW} />);
    expect(screen.getAllByText("Twin")).toHaveLength(1);
  });
});

describe("BooksPage", () => {
  it("shows the empty state on 404", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 404 }));
    render(<BooksPage />);
    expect(await screen.findByText("No books imported yet")).toBeInTheDocument();
  });

  it("shows the error state on a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    render(<BooksPage />);
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
  });
});
