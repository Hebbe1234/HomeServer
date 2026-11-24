import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Birthday } from "../api/birthdays";
import { BirthdayNote, dayLabel } from "./BirthdayNote";

function birthday(extra: Partial<Birthday> = {}): Birthday {
  return {
    name: "Mette",
    date: "2026-12-01",
    days_until: 7,
    turning: 36,
    notes: null,
    gift_ideas: [],
    ...extra,
  };
}

describe("dayLabel", () => {
  it("says today, tomorrow and in N days", () => {
    expect(dayLabel(0)).toBe("today");
    expect(dayLabel(1)).toBe("tomorrow");
    expect(dayLabel(5)).toBe("in 5 days");
  });
});

describe("BirthdayNote", () => {
  it("renders nothing when the list is empty", () => {
    const { container } = render(<BirthdayNote birthdays={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows name, day label and the age being turned", () => {
    render(<BirthdayNote birthdays={[birthday()]} />);
    expect(screen.getByRole("region", { name: "Birthdays" })).toBeInTheDocument();
    const item = screen.getByRole("listitem");
    expect(item).toHaveTextContent("Mette");
    expect(item).toHaveTextContent("in 7 days");
    expect(item).toHaveTextContent("turns 36");
  });

  it("leaves out the age when the birth year is unknown", () => {
    render(<BirthdayNote birthdays={[birthday({ turning: null, days_until: 0 })]} />);
    const item = screen.getByRole("listitem");
    expect(item).toHaveTextContent("today");
    expect(item).not.toHaveTextContent("turns");
  });

  it("marks a birthday that has an open gift idea", () => {
    render(
      <BirthdayNote
        birthdays={[
          birthday({ name: "Mette", gift_ideas: ["blue scarf"] }),
          birthday({ name: "Lars", days_until: 1 }),
        ]}
      />,
    );
    const [mette, lars] = screen.getAllByRole("listitem");
    expect(mette).toHaveTextContent("gift idea");
    expect(lars).not.toHaveTextContent("gift idea");
    expect(lars).toHaveTextContent("tomorrow");
  });
});
