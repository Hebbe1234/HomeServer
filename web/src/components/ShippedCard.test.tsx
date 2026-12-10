import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Shipped } from "../api/shipped";
import { ShippedCard } from "./ShippedCard";

const SUNDAY = new Date(2026, 11, 6, 9, 0);
const WEDNESDAY = new Date(2026, 11, 9, 9, 0);

function log(extra: Partial<Shipped> = {}): Shipped {
  return {
    week: "2026-W49",
    items: [
      { area: "Edition", sentence: "Edition: daily build", link: "#/edition" },
      { area: "Fuel", sentence: "Fuel: cheaper", link: null },
    ],
    generated_at: "2026-12-06T07:00:00Z",
    dismissed: false,
    ...extra,
  };
}

describe("ShippedCard", () => {
  it("lists the sentences with links on Sunday", () => {
    render(<ShippedCard shipped={log()} now={SUNDAY} onDismiss={() => {}} />);
    expect(screen.getByRole("link", { name: "Edition: daily build" })).toHaveAttribute("href", "#/edition");
    expect(screen.getByText("Fuel: cheaper")).toBeInTheDocument();
  });

  it("calls onDismiss on a tap", () => {
    const onDismiss = vi.fn();
    render(<ShippedCard shipped={log()} now={SUNDAY} onDismiss={onDismiss} />);
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    expect(onDismiss).toHaveBeenCalledOnce();
  });

  it.each([
    ["dismissed", log({ dismissed: true }), SUNDAY],
    ["empty", log({ items: [] }), SUNDAY],
    ["not loaded", null, SUNDAY],
    ["mid-week", log(), WEDNESDAY],
  ])("renders nothing when %s", (_name, shipped, now) => {
    const { container } = render(<ShippedCard shipped={shipped} now={now} onDismiss={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
});
