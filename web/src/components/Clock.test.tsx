import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Clock } from "./Clock";

describe("Clock", () => {
  it("shows HH:MM with leading zeros, 24 hour", () => {
    render(<Clock now={new Date(2026, 10, 23, 7, 5)} />);
    expect(screen.getByText("07:05")).toBeInTheDocument();
  });

  it.each([
    [new Date(2026, 10, 23, 0, 0), "00:00"],
    [new Date(2026, 10, 23, 12, 0), "12:00"],
    [new Date(2026, 10, 23, 19, 42), "19:42"],
    [new Date(2026, 10, 23, 23, 59), "23:59"],
  ])("formats %s as %s", (moment, text) => {
    render(<Clock now={moment} />);
    expect(screen.getByText(text)).toBeInTheDocument();
  });

  it("is a machine-readable time element too", () => {
    render(<Clock now={new Date(2026, 10, 23, 19, 42)} />);
    expect(screen.getByText("19:42").tagName).toBe("TIME");
    expect(screen.getByText("19:42")).toHaveAttribute("datetime", "19:42");
  });
});
