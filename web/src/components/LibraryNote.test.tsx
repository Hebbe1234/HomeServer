import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Library } from "../api/library";
import { LibraryNote } from "./LibraryNote";

const NOW = new Date("2026-11-24T12:00:00Z");

function library(extra: Partial<Library> = {}): Library {
  return {
    loans: [
      { id: "2", title: "Life of Pi", due: "2026-12-07", overdue: false },
      { id: "1", title: "City of dragons", due: "2026-12-01", overdue: false },
    ],
    reservations: [{ id: "r1", title: "Staten", state: "waiting", pickup_by: null }],
    next_due: "2026-12-01",
    overdue_count: 0,
    ready_count: 0,
    reservations_total: 1,
    as_of: "2026-11-24T11:50:00Z",
    stale: false,
    ...extra,
  };
}

describe("LibraryNote", () => {
  it("shows the errand walk line when the hub suggests one", () => {
    const line = "Errand walk tomorrow 09:00-10:00 to Hovedbiblioteket: return Bog (1 km).";
    render(<LibraryNote library={library({ errand_walk: line })} now={NOW} />);
    expect(screen.getByText(line)).toBeInTheDocument();
  });

  it("shows no errand line without a suggestion", () => {
    render(<LibraryNote library={library()} now={NOW} />);
    expect(screen.queryByText(/Errand walk/)).toBeNull();
  });

  it("shows how many books are currently lent in the title", () => {
    render(<LibraryNote library={library()} now={NOW} />);
    expect(screen.getByRole("heading", { name: /Library/ })).toHaveTextContent("Library 2");
  });

  it("links the title to the library page with a chevron", () => {
    render(<LibraryNote library={library()} now={NOW} />);
    const link = screen.getByRole("link", { name: /Library/ });
    expect(link).toHaveAttribute("href", "#/s/library");
    expect(link).toHaveTextContent("Library 2 ›");
  });

  it("counts loans only, not reservations, and shows 0 when nothing is lent", () => {
    render(<LibraryNote library={library({ loans: [] })} now={NOW} />);
    expect(screen.getByRole("heading", { name: /Library/ })).toHaveTextContent("Library 0");
  });

  it("lists loans soonest first with their due dates", () => {
    render(<LibraryNote library={library()} now={NOW} />);
    const items = screen.getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("1 Dec City of dragons");
    expect(items[1]).toHaveTextContent("7 Dec Life of Pi");
  });

  it("says how many are reserved and that none are ready", () => {
    render(<LibraryNote library={library()} now={NOW} />);
    expect(screen.getByText(/None ready to pick up/)).toHaveTextContent("1 reserved");
  });

  it("highlights ready reservations with their pickup date", () => {
    render(
      <LibraryNote
        library={library({
          ready_count: 1,
          reservations: [{ id: "r1", title: "Staten", state: "ready", pickup_by: "2026-11-30" }],
        })}
        now={NOW}
      />,
    );
    expect(screen.getByText("1 ready to pick up")).toBeInTheDocument();
    expect(screen.getByText("Staten — by 30 Nov")).toBeInTheDocument();
  });

  it("flags overdue loans", () => {
    render(
      <LibraryNote
        library={library({
          overdue_count: 1,
          loans: [{ id: "1", title: "Late book", due: "2026-11-20", overdue: true }],
        })}
        now={NOW}
      />,
    );
    expect(screen.getByText("1 overdue")).toBeInTheDocument();
  });

  it("shows a placeholder for a record number instead of a title", () => {
    render(
      <LibraryNote
        library={library({ loans: [{ id: "9", title: "990002282030305765", due: "2026-12-03", overdue: false }] })}
        now={NOW}
      />,
    );
    expect(screen.getByText("Title unavailable")).toBeInTheDocument();
    expect(screen.queryByText(/990002282030305765/)).toBeNull();
  });

  it("collapses long lists into a count", () => {
    const loans = Array.from({ length: 6 }, (_, i) => ({
      id: String(i),
      title: `Book ${i}`,
      due: `2026-12-0${i + 1}`,
      overdue: false,
    }));
    render(<LibraryNote library={library({ loans })} now={NOW} />);
    expect(screen.getByText("+2 more")).toBeInTheDocument();
  });

  it("says when nothing is borrowed", () => {
    render(<LibraryNote library={library({ loans: [], reservations: [], reservations_total: 0 })} now={NOW} />);
    expect(screen.getByText("Nothing borrowed")).toBeInTheDocument();
  });

  it("notes stale data", () => {
    render(<LibraryNote library={library({ stale: true, as_of: "2026-11-24T09:00:00Z" })} now={NOW} />);
    expect(screen.getByText("Library: 3 h old")).toBeInTheDocument();
  });

  it("marks loans due within 7 days as soon, others not", () => {
    render(<LibraryNote library={library()} now={NOW} />);
    const soon = screen.getByText("City of dragons").closest("li");
    const later = screen.getByText("Life of Pi").closest("li");
    expect(soon).toHaveClass("library-soon");
    expect(later).not.toHaveClass("library-soon");
  });
});
