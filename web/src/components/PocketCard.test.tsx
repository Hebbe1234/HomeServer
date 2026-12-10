import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Pocket } from "../api/pocket";
import { PocketCard } from "./PocketCard";

const pocket: Pocket = {
  items: [
    { kind: "return", text: "Return Dune", reason: "due today" },
    { kind: "weather", text: "Umbrella", reason: "rain likely at 17:00" },
  ],
  leave_by: "2026-12-10T08:00:00+01:00",
  show_from: "2026-12-10T07:15:00+01:00",
  return_time: "2026-12-10T17:00:00+01:00",
  leave_by_source: "presence",
  return_time_source: "fallback",
};

describe("PocketCard", () => {
  it("in the window: lists items with their reasons", () => {
    render(<PocketCard pocket={pocket} now={new Date("2026-12-10T07:30:00+01:00")} />);
    expect(screen.getByRole("region", { name: "Take with you" })).toBeInTheDocument();
    expect(screen.getByText("Return Dune")).toBeInTheDocument();
    expect(screen.getByText("due today")).toBeInTheDocument();
    expect(screen.getByText("Umbrella")).toBeInTheDocument();
    expect(screen.getByText("rain likely at 17:00")).toBeInTheDocument();
  });

  it("outside the window: nothing", () => {
    const { container } = render(<PocketCard pocket={pocket} now={new Date("2026-12-10T10:00:00+01:00")} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("empty: nothing", () => {
    const { container } = render(
      <PocketCard pocket={{ ...pocket, items: [] }} now={new Date("2026-12-10T07:30:00+01:00")} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("no data: nothing", () => {
    const { container } = render(<PocketCard pocket={null} now={new Date("2026-12-10T07:30:00+01:00")} />);
    expect(container).toBeEmptyDOMElement();
  });
});
