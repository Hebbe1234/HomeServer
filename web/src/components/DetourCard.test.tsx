import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Detour } from "../api/detour";
import { DetourCard } from "./DetourCard";

const NETTO: Detour = { place: "Netto", tasks: ["Batterier", "Mælk"], extra_minutes: 3.2, stop: ["Netto", "Apotek"] };
const APOTEK: Detour = { place: "Apotek", tasks: ["Creme", "Plaster"], extra_minutes: 3.4, stop: ["Netto", "Apotek"] };

describe("DetourCard", () => {
  it("shows the cheapest detour with the errands of its whole stop", () => {
    render(<DetourCard detours={[APOTEK, NETTO]} />);
    expect(screen.getByText("Netto: +3 min on today's drive home, 4 errands in one stop")).toBeInTheDocument();
  });

  it("is singular for one errand", () => {
    const one: Detour = { place: "Posthus", tasks: ["Pakke"], extra_minutes: 1.4, stop: ["Posthus"] };
    render(<DetourCard detours={[one]} />);
    expect(screen.getByText("Posthus: +1 min on today's drive home, 1 errand in one stop")).toBeInTheDocument();
  });

  it("is hidden when there are no detours", () => {
    const { container } = render(<DetourCard detours={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden without an answer", () => {
    const { container } = render(<DetourCard detours={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
