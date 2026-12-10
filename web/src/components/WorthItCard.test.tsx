import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { formatAgo, formatKr, type WorthItCardData } from "../api/worthIt";
import { WorthItCard } from "./WorthItCard";

afterEach(() => vi.unstubAllGlobals());

const CARD: WorthItCardData = {
  transaction_id: "t-1",
  date: "2026-12-03",
  amount: 899,
  category: "Electronics",
  days_ago: 22,
};

function serve(status = 200) {
  const mock = vi.fn(async () => new Response("{}", { status }));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("WorthItCard", () => {
  it("renders nothing without a card", () => {
    const { container } = render(<WorthItCard card={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("asks about the purchase with three tap targets", () => {
    render(<WorthItCard card={CARD} />);
    expect(screen.getByText(/Three weeks ago: 899 kr, Electronics \(3 Dec\)\. Worth it\?/)).toBeVisible();
    for (const name of ["Yes", "Meh", "No"]) expect(screen.getByRole("button", { name })).toBeEnabled();
  });

  it("posts the verdict once and the card disappears", async () => {
    const mock = serve();
    const { container } = render(<WorthItCard card={CARD} />);
    await userEvent.click(screen.getByRole("button", { name: "Meh" }));
    expect(container).toBeEmptyDOMElement();
    expect(mock).toHaveBeenCalledTimes(1);
    expect(mock).toHaveBeenCalledWith(
      "/worth-it/t-1",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ verdict: "meh" }) }),
    );
  });

  it("keeps the card and offers a retry when the hub fails", async () => {
    const mock = serve(502);
    render(<WorthItCard card={CARD} />);
    await userEvent.click(screen.getByRole("button", { name: "No" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Tap again to retry/);
    expect(screen.getByRole("button", { name: "No" })).toBeEnabled();

    mock.mockImplementation(async () => new Response("{}", { status: 200 }));
    await userEvent.click(screen.getByRole("button", { name: "No" }));
    expect(screen.queryByRole("button", { name: "No" })).toBeNull();
    expect(mock).toHaveBeenCalledTimes(2);
  });
});

describe("worth it formatting", () => {
  it("words the age and the amount", () => {
    expect(formatAgo(12)).toBe("12 days ago");
    expect(formatAgo(21)).toBe("Three weeks ago");
    expect(formatAgo(80)).toBe("11 weeks ago");
    expect(formatKr(1250)).toBe("1 250 kr");
    expect(formatKr(899)).toBe("899 kr");
  });
});
