import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ContrarianPick } from "../api/contrarian";
import { ContrarianCard, contrarianLine } from "./ContrarianCard";

function pick(extra: Partial<ContrarianPick> = {}): ContrarianPick {
  return {
    id: 7,
    month: "2026-12",
    tmdb_id: 10,
    title: "Hiroshima mon amour",
    year: 1959,
    poster_path: "/p.jpg",
    reason: "Du har aldrig set noget fra før 1970.",
    available_on: "jellyfin",
    verdict: null,
    verdict_at: null,
    ...extra,
  };
}

describe("ContrarianCard", () => {
  it("shows poster, title, reason, where it is available and three verdict buttons", () => {
    render(<ContrarianCard pick={pick()} onVerdict={vi.fn()} />);
    expect(screen.getByText("Hiroshima mon amour")).toBeInTheDocument();
    expect(screen.getByText(/Du har aldrig set noget fra før 1970/)).toBeInTheDocument();
    expect(screen.getByText(/Jellyfin/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Hiroshima mon amour" })).toHaveAttribute(
      "src",
      "https://image.tmdb.org/t/p/w185/p.jpg",
    );
    for (const name of ["Loved it", "Fine", "Not for me"]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
  });

  it("is hidden without a pick", () => {
    const { container } = render(<ContrarianCard pick={null} onVerdict={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("sends the verdict and then shows the answer instead of the buttons", async () => {
    const onVerdict = vi.fn().mockResolvedValue(undefined);
    render(<ContrarianCard pick={pick()} onVerdict={onVerdict} />);
    fireEvent.click(screen.getByRole("button", { name: "Not for me" }));
    expect(onVerdict).toHaveBeenCalledWith(7, "not_for_me");
    await waitFor(() => expect(screen.getByText("Your verdict: not for me")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Fine" })).not.toBeInTheDocument();
  });

  it("shows an existing verdict and no buttons", () => {
    render(<ContrarianCard pick={pick({ verdict: "loved" })} onVerdict={vi.fn()} />);
    expect(screen.getByText("Your verdict: loved it")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Fine" })).not.toBeInTheDocument();
  });

  it("keeps the buttons and says so when saving fails", async () => {
    render(<ContrarianCard pick={pick()} onVerdict={vi.fn().mockRejectedValue(new Error("x"))} />);
    fireEvent.click(screen.getByRole("button", { name: "Fine" }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Fine" })).toBeInTheDocument();
  });

  it("falls back to a text placeholder without a poster", () => {
    render(<ContrarianCard pick={pick({ poster_path: null })} onVerdict={vi.fn()} />);
    expect(screen.queryByRole("img", { name: "Hiroshima mon amour" })?.tagName).not.toBe("IMG");
  });
});

describe("contrarianLine", () => {
  it("names the pick and where to watch it, or is null", () => {
    expect(contrarianLine(pick())).toBe("Contrarian pick: Hiroshima mon amour (1959), in your Jellyfin library");
    expect(contrarianLine(pick({ available_on: "streaming", year: null }))).toBe(
      "Contrarian pick: Hiroshima mon amour, on your streaming services",
    );
    expect(contrarianLine(pick({ verdict: "fine" }))).toBeNull();
    expect(contrarianLine(null)).toBeNull();
  });
});
