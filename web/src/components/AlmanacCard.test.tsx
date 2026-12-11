import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { AlmanacItem } from "../api/almanac";
import { AlmanacCard, almanacCards, snoozeDays } from "./AlmanacCard";

const item = (id: string, days: number, over: Partial<AlmanacItem> = {}): AlmanacItem => ({
  id,
  title: `Title ${id}`,
  url: "https://example.test",
  date: "2026-12-31",
  days_until: days,
  approx: false,
  ...over,
});

describe("almanacCards", () => {
  it("only keeps dates inside the 21-day window and at most two", () => {
    const shown = almanacCards([item("a", 30), item("b", 20), item("c", 5), item("d", 3)]);
    expect(shown.map((i) => i.id)).toEqual(["b", "c"]);
  });
  it("is empty without items", () => {
    expect(almanacCards(null)).toEqual([]);
  });
});

describe("snoozeDays", () => {
  it("snoozes three days but never past the date itself", () => {
    expect(snoozeDays(20)).toBe(3);
    expect(snoozeDays(2)).toBe(2);
  });
});

describe("AlmanacCard", () => {
  it("shows nothing when nothing is in the window", () => {
    const { container } = render(<AlmanacCard items={[item("a", 40)]} onDismiss={vi.fn()} onSnooze={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is quiet at 21 days and escalates at 7", () => {
    render(<AlmanacCard items={[item("a", 20), item("b", 6)]} onDismiss={vi.fn()} onSnooze={vi.fn()} />);
    const quiet = screen.getByText(/Title a/).closest("li");
    const urgent = screen.getByText(/Title b/).closest("li");
    expect(quiet).toHaveAttribute("data-urgent", "false");
    expect(urgent).toHaveAttribute("data-urgent", "true");
    expect(screen.getByText(/in 20 days/)).toBeInTheDocument();
  });

  it("dismiss calls the hub and the card vanishes", async () => {
    const onDismiss = vi.fn(async () => {});
    render(<AlmanacCard items={[item("a", 10)]} onDismiss={onDismiss} onSnooze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onDismiss).toHaveBeenCalledWith("a");
    expect(screen.queryByText(/Title a/)).toBeNull();
  });

  it("snooze hides it for a few days", async () => {
    const onSnooze = vi.fn(async () => {});
    render(<AlmanacCard items={[item("a", 10)]} onDismiss={vi.fn()} onSnooze={onSnooze} />);
    await userEvent.click(screen.getByRole("button", { name: "Snooze" }));
    expect(onSnooze).toHaveBeenCalledWith("a", 3);
    expect(screen.queryByText(/Title a/)).toBeNull();
  });

  it("offers no snooze on the day itself", () => {
    render(<AlmanacCard items={[item("a", 0)]} onDismiss={vi.fn()} onSnooze={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Snooze" })).toBeNull();
    expect(screen.getByText(/today/)).toBeInTheDocument();
  });

  it("keeps the card and shows an error when the hub refuses", async () => {
    const onDismiss = vi.fn(async () => {
      throw new Error("x");
    });
    render(<AlmanacCard items={[item("a", 10)]} onDismiss={onDismiss} onSnooze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/Title a/)).toBeInTheDocument();
  });
});
