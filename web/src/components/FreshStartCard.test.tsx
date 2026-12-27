import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { FreshStartOffer } from "../api/freshStart";
import { FreshStartCard } from "./FreshStartCard";

const OFFER: FreshStartOffer = {
  id: 7,
  kind: "goal",
  name: "Run twice a week",
  message: "Monday is a clean page. Restart 'Run twice a week' at half the old target?",
};

describe("FreshStartCard", () => {
  it("is hidden when there is no offer", () => {
    const { container } = render(<FreshStartCard offer={null} onAct={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the message with both buttons", () => {
    render(<FreshStartCard offer={OFFER} onAct={vi.fn()} />);
    expect(screen.getByText(OFFER.message)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Restart (smaller)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Let it go" })).toBeInTheDocument();
  });

  it("restarts and then disappears after one tap", async () => {
    const onAct = vi.fn().mockResolvedValue(undefined);
    render(<FreshStartCard offer={OFFER} onAct={onAct} />);
    await userEvent.click(screen.getByRole("button", { name: "Restart (smaller)" }));
    expect(onAct).toHaveBeenCalledWith(7, "restart");
    expect(screen.queryByText(OFFER.message)).toBeNull();
  });

  it("lets it go", async () => {
    const onAct = vi.fn().mockResolvedValue(undefined);
    render(<FreshStartCard offer={OFFER} onAct={onAct} />);
    await userEvent.click(screen.getByRole("button", { name: "Let it go" }));
    expect(onAct).toHaveBeenCalledWith(7, "drop");
    expect(screen.queryByText(OFFER.message)).toBeNull();
  });

  it("stays and says so when the hub refuses", async () => {
    const onAct = vi.fn().mockRejectedValue(new Error("HTTP 500"));
    render(<FreshStartCard offer={OFFER} onAct={onAct} />);
    await userEvent.click(screen.getByRole("button", { name: "Let it go" }));
    expect(screen.getByText(OFFER.message)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });
});
