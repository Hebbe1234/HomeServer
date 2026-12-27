import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Stockpile } from "../api/stockpile";
import { StockpileLine } from "./StockpileLine";

const OFFER: Stockpile = {
  offer: {
    text: "Rain on Saturday. Add 3 watchlist films to the shelf? (Dune, Past Lives, Anatomy of a Fall)",
    total_gb: 12,
    films: [],
  },
  added: [],
};
const ADDED: Stockpile = {
  offer: null,
  added: [
    { id: 1, title: "Dune" },
    { id: 2, title: "Past Lives" },
  ],
};

describe("StockpileLine", () => {
  it("is hidden while unknown and when there is nothing to offer or undo", () => {
    const { container, rerender } = render(<StockpileLine stockpile={null} onAdd={vi.fn()} onUndo={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<StockpileLine stockpile={{ offer: null, added: [] }} onAdd={vi.fn()} onUndo={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the offer with an Add button that adds only on tap", async () => {
    const onAdd = vi.fn().mockResolvedValue(undefined);
    render(<StockpileLine stockpile={OFFER} onAdd={onAdd} onUndo={vi.fn()} />);
    expect(screen.getByText(/Rain on Saturday\. Add 3 watchlist films/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    expect(onAdd).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(onAdd).toHaveBeenCalledTimes(1));
  });

  it("shows what was added with an Undo button", async () => {
    const onUndo = vi.fn().mockResolvedValue(undefined);
    render(<StockpileLine stockpile={ADDED} onAdd={vi.fn()} onUndo={onUndo} />);
    expect(screen.getByText("Added to the shelf: Dune, Past Lives")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(onUndo).toHaveBeenCalledTimes(1));
  });

  it("says so when the hub could not do it", async () => {
    const onAdd = vi.fn().mockRejectedValue(new Error("no"));
    render(<StockpileLine stockpile={OFFER} onAdd={onAdd} onUndo={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not add the films");
  });
});
