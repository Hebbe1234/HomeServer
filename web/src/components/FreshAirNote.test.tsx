import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { FreshAir } from "../api/freshAir";
import { FreshAirNote } from "./FreshAirNote";

const TEXT = "3 days indoors; Tomorrow 09:00-12:00 is dry and mild, and your calendar is free";

describe("FreshAirNote", () => {
  it("shows the suggestion line", () => {
    const fresh: FreshAir = { streak_days: 3, text: TEXT, starts_at: "2026-11-26T08:00:00Z", ends_at: "2026-11-26T11:00:00Z" };
    render(<FreshAirNote freshAir={fresh} />);
    expect(screen.getByText(TEXT)).toBeInTheDocument();
  });

  it("is hidden below the threshold or without a slot (no text)", () => {
    const none: FreshAir = { streak_days: 1, text: null, starts_at: null, ends_at: null };
    const { container } = render(<FreshAirNote freshAir={none} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden without an answer", () => {
    const { container } = render(<FreshAirNote freshAir={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
