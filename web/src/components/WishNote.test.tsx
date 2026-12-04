import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Wish, Wishes } from "../api/coolingOff";
import { WishNote } from "./WishNote";

function wish(over: Partial<Wish> = {}): Wish {
  return { id: 1, name: "Kindle", price: 1099, link: null, decide_on: "2026-12-18", due: false, outcome: null, ...over };
}

function drawer(open: Wish[], over: Partial<Wishes> = {}): Wishes {
  return { cooling_off_days: 14, saved_total: 0, open, decided: [], ...over };
}

const due = wish({
  due: true,
  card: {
    budget: { available: true, category: { available: true }, left_to_spend: { available: true } },
    duplicates: [],
    lines: ["Fun money: 800 kr left, over by 299 kr", "Already in your library: Kindle manual"],
  },
});

function setup(wishes: Wishes | null) {
  const add = vi.fn(async () => wish());
  const answer = vi.fn(async () => wish());
  const refresh = vi.fn();
  render(<WishNote wishes={wishes} add={add} answer={answer} refresh={refresh} />);
  return { add, answer, refresh };
}

describe("WishNote", () => {
  it("renders nothing until the hub has answered", () => {
    const { container } = render(
      <WishNote wishes={null} add={vi.fn()} answer={vi.fn()} refresh={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows no card when nothing is due, only the add button", () => {
    setup(drawer([wish()]));
    expect(screen.queryByRole("article")).toBeNull();
    expect(screen.queryByRole("button", { name: "Buy" })).toBeNull();
    expect(screen.getByRole("button", { name: "I want this" })).toBeInTheDocument();
  });

  it("adds an item from the one-line form and reloads", async () => {
    const { add, refresh } = setup(drawer([]));
    fireEvent.click(screen.getByRole("button", { name: "I want this" }));
    const save = screen.getByRole("button", { name: "Park it" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("What do you want?"), { target: { value: " Kindle " } });
    fireEvent.change(screen.getByLabelText("Price in kr"), { target: { value: "1099" } });
    fireEvent.click(save);
    await waitFor(() => expect(add).toHaveBeenCalledWith({ name: "Kindle", price: 1099 }));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "I want this" })).toBeInTheDocument();
  });

  it("keeps the input and says so when saving fails", async () => {
    const add = vi.fn(async () => {
      throw new Error("down");
    });
    render(<WishNote wishes={drawer([])} add={add} answer={vi.fn()} refresh={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "I want this" }));
    fireEvent.change(screen.getByLabelText("What do you want?"), { target: { value: "Lamp" } });
    fireEvent.change(screen.getByLabelText("Price in kr"), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Park it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
    expect(screen.getByLabelText("What do you want?")).toHaveValue("Lamp");
  });

  it("shows the decision card for a due item and answering removes it", async () => {
    const { answer, refresh } = setup(drawer([due]));
    expect(screen.getByText(/Still want Kindle\?/)).toBeInTheDocument();
    expect(screen.getByText("Fun money: 800 kr left, over by 299 kr")).toBeInTheDocument();
    expect(screen.getByText("Already in your library: Kindle manual")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Drop" }));
    await waitFor(() => expect(answer).toHaveBeenCalledWith(1, "drop"));
    await waitFor(() => expect(screen.queryByText(/Still want Kindle\?/)).toBeNull());
    expect(refresh).toHaveBeenCalled();
  });

  it("offers Buy and Wait too", async () => {
    const { answer } = setup(drawer([due]));
    fireEvent.click(screen.getByRole("button", { name: "Wait" }));
    await waitFor(() => expect(answer).toHaveBeenCalledWith(1, "wait"));
  });

  it("keeps the card and reports a failed answer", async () => {
    const answer = vi.fn(async () => {
      throw new Error("409");
    });
    render(<WishNote wishes={drawer([due])} add={vi.fn()} answer={answer} refresh={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Buy" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/Still want Kindle\?/)).toBeInTheDocument();
  });
});
