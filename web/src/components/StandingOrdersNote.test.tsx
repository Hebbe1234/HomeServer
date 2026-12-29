import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { StandingOrders } from "../api/standingOrders";
import { StandingOrdersNote } from "./StandingOrdersNote";

const base: StandingOrders = { groups: [], not_armed: 0 };

describe("StandingOrdersNote", () => {
  it("is hidden when every promise is armed", () => {
    const { container } = render(<StandingOrdersNote orders={base} link />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden without an answer", () => {
    const { container } = render(<StandingOrdersNote orders={null} link />);
    expect(container).toBeEmptyDOMElement();
  });

  it("links to the page when one promise is not armed", () => {
    render(<StandingOrdersNote orders={{ ...base, not_armed: 1 }} link />);
    expect(screen.getByRole("link", { name: "1 promise is not armed" })).toHaveAttribute(
      "href",
      "#/s/standing-orders",
    );
  });

  it("counts several", () => {
    render(<StandingOrdersNote orders={{ ...base, not_armed: 3 }} link />);
    expect(screen.getByText("3 promises are not armed")).toBeInTheDocument();
  });
});
