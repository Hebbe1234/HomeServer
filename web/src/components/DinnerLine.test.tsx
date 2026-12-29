import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { weekOf } from "../api/meals";
import { DinnerLine } from "./DinnerLine";

describe("weekOf", () => {
  it("gives the ISO week and its seven dates", () => {
    const w = weekOf(new Date(2026, 11, 15));
    expect(w.week).toBe("2026-W51");
    expect(w.days[0]).toBe("2026-12-14");
    expect(w.days[6]).toBe("2026-12-20");
    expect(weekOf(new Date(2027, 0, 1)).week).toBe("2026-W53");
  });
});

describe("DinnerLine", () => {
  it("is absent without a plan", () => {
    const { container } = render(<DinnerLine meals={null} />);
    expect(container).toBeEmptyDOMElement();
    const { container: c2 } = render(<DinnerLine meals={{ today: null, tomorrow: null }} />);
    expect(c2).toBeEmptyDOMElement();
  });

  it("shows tonight's dinner and links to the page", () => {
    render(<DinnerLine meals={{ today: { date: "2026-12-15", name: "Pancakes", recipe_id: 1 }, tomorrow: null }} />);
    expect(screen.getByRole("link", { name: "Dinner: Pancakes" })).toHaveAttribute("href", "#/meals");
  });

  it("falls back to tomorrow", () => {
    render(<DinnerLine meals={{ today: null, tomorrow: { date: "2026-12-16", name: "Soup", recipe_id: null } }} />);
    expect(screen.getByRole("link", { name: "Dinner tomorrow: Soup" })).toBeInTheDocument();
  });
});
