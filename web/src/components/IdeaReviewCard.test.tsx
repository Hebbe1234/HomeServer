import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Idea } from "../api/admin";
import { IdeaReviewCard } from "./IdeaReviewCard";

const idea = (number: number, over: Partial<Idea> = {}): Idea => ({
  number,
  title: `Idea ${number}`,
  url: `https://example.test/${number}`,
  labels: [],
  origin: "agent",
  epic: false,
  needs_human: false,
  status: "inbox",
  created_at: null,
  excerpt: "",
  theme: null,
  ...over,
});

const QUEUE = [idea(1, { excerpt: "A short description", theme: "home", created_at: "2026-12-10T10:00:00Z" }), idea(2), idea(3)];

function setup(queue: Idea[] = QUEUE, onDecide = vi.fn(async () => {}), onUndo = vi.fn()) {
  render(<IdeaReviewCard queue={queue} onDecide={onDecide} onUndo={onUndo} />);
  return { onDecide, onUndo };
}

describe("IdeaReviewCard", () => {
  it("shows the first idea with its description, theme and place in the queue", () => {
    setup();
    expect(screen.getByText("Idea 1")).toBeInTheDocument();
    expect(screen.getByText("A short description")).toBeInTheDocument();
    expect(screen.getByText(/home/)).toBeInTheDocument();
    expect(screen.getByText("1 of 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve + breakdown" })).toBeInTheDocument();
  });

  it("decides with the keys a, p and r and moves on to the next idea", async () => {
    const { onDecide } = setup();
    await userEvent.keyboard("a");
    expect(onDecide).toHaveBeenLastCalledWith(1, "approve");
    expect(await screen.findByText("Idea 2")).toBeInTheDocument();
    await userEvent.keyboard("p");
    expect(onDecide).toHaveBeenLastCalledWith(2, "park");
    expect(await screen.findByText("Idea 3")).toBeInTheDocument();
    await userEvent.keyboard("r");
    expect(onDecide).toHaveBeenLastCalledWith(3, "reject");
    expect(await screen.findByText("Nothing to review")).toBeInTheDocument();
  });

  it("ignores the keys while typing in a field", async () => {
    const { onDecide } = setup();
    document.body.insertAdjacentHTML("beforeend", '<input aria-label="note" />');
    await userEvent.click(screen.getByLabelText("note"));
    await userEvent.keyboard("arp");
    expect(onDecide).not.toHaveBeenCalled();
    screen.getByLabelText("note").remove();
  });

  it("ignores a held key: a repeat must not decide the next idea", async () => {
    const { onDecide } = setup();
    fireEvent.keyDown(document, { key: "r", repeat: true });
    expect(onDecide).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "r" });
    expect(onDecide).toHaveBeenCalledTimes(1);
  });

  it("says Loading while the list has not arrived, not Nothing to review", () => {
    render(<IdeaReviewCard queue={[]} loading onDecide={vi.fn(async () => {})} onUndo={vi.fn()} />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("Nothing to review")).toBeNull();
  });

  it("drops focus from the button after a decision so Enter cannot decide the next idea", async () => {
    const { onDecide } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Approve + breakdown" }));
    await screen.findByText("Idea 2");
    expect(document.activeElement).toBe(document.body);
    await userEvent.keyboard("{Enter}");
    expect(onDecide).toHaveBeenCalledTimes(1);
  });

  it("counts only ideas still in the queue", async () => {
    const onDecide = vi.fn(async () => {});
    const { rerender } = render(<IdeaReviewCard queue={QUEUE} onDecide={onDecide} onUndo={vi.fn()} />);
    await userEvent.keyboard("p");
    await screen.findByText("Idea 2");
    rerender(<IdeaReviewCard queue={QUEUE.slice(1)} onDecide={onDecide} onUndo={vi.fn()} />);
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
  });

  describe("when the idea changes under the owner", () => {
    afterEach(() => vi.useRealTimers());

    it("ignores keys for 400 ms, then works again", async () => {
      vi.useFakeTimers();
      const onDecide = vi.fn(async () => {});
      const { rerender } = render(<IdeaReviewCard queue={QUEUE} onDecide={onDecide} onUndo={vi.fn()} />);
      rerender(<IdeaReviewCard queue={QUEUE.slice(1)} onDecide={onDecide} onUndo={vi.fn()} />); // #1 vanished elsewhere
      fireEvent.keyDown(document, { key: "r" });
      expect(onDecide).not.toHaveBeenCalled();
      await act(async () => {
        vi.advanceTimersByTime(401);
      });
      fireEvent.keyDown(document, { key: "r" });
      expect(onDecide).toHaveBeenCalledWith(2, "reject");
    });

    it("does not lock after the owner's own decision", async () => {
      vi.useFakeTimers();
      const onDecide = vi.fn(async () => {});
      render(<IdeaReviewCard queue={QUEUE} onDecide={onDecide} onUndo={vi.fn()} />);
      fireEvent.keyDown(document, { key: "p" });
      fireEvent.keyDown(document, { key: "r" });
      expect(onDecide).toHaveBeenCalledTimes(2);
    });
  });

  it("shows an empty state", () => {
    setup([]);
    expect(screen.getByText("Nothing to review")).toBeInTheDocument();
  });

  it("keeps the same idea and shows the error when a decision fails", async () => {
    const onDecide = vi.fn(async () => {
      throw new Error("GitHub request failed");
    });
    setup(QUEUE, onDecide);
    await userEvent.click(screen.getByRole("button", { name: "Approve + breakdown" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("GitHub request failed");
    expect(screen.getByText("Idea 1")).toBeInTheDocument();
    expect(screen.getByText("1 of 3")).toBeInTheDocument();
  });

  it("offers undo after a reject and brings the idea back", async () => {
    const { onUndo } = setup();
    await userEvent.keyboard("r");
    expect(await screen.findByText(/Rejected #1/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(onUndo).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.getByText("Idea 1")).toBeInTheDocument());
  });

  it("goes on with the next idea when the queue shrinks underneath it", async () => {
    const { rerender } = render(<IdeaReviewCard queue={QUEUE} onDecide={vi.fn(async () => {})} onUndo={vi.fn()} />);
    rerender(<IdeaReviewCard queue={QUEUE.slice(1)} onDecide={vi.fn(async () => {})} onUndo={vi.fn()} />);
    expect(await screen.findByText("Idea 2")).toBeInTheDocument();
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
  });

  it("badges a papercut so it is clear it came from the owner's own note", () => {
    setup([idea(9, { papercut: true })]);
    expect(screen.getByText("Papercut")).toBeInTheDocument();
  });

  it("badges epics and ideas that need the owner", () => {
    setup([idea(9, { epic: true, needs_human: true })]);
    expect(screen.getByText("Epic")).toBeInTheDocument();
    expect(screen.getByText("Needs you")).toBeInTheDocument();
  });
});
