import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Sealed } from "../api/sealed";
import { SealedCard, countdownText } from "./SealedCard";

const NOW = new Date("2026-12-20T10:00:00Z");

function sealed(extra: Partial<Sealed> = {}): Sealed {
  return {
    id: 4,
    label: "Forseglet aften, tag en jakke på",
    date: "2026-12-20",
    reveal_at: "2026-12-20T12:15:00Z",
    status: "sealed",
    alternatives_left: 2,
    ...extra,
  };
}

const REVEALED = sealed({
  status: "revealed",
  event: {
    title: "Secret Film",
    kind: "cinema",
    venue: "Biografen",
    starts_at: "2026-12-20T18:30:00Z",
    ends_at: null,
    url: null,
    price: null,
  },
  travel_seconds: 1500,
});

describe("countdownText", () => {
  it("counts down from the server's reveal_at", () => {
    expect(countdownText("2026-12-20T12:15:00Z", NOW)).toBe("2 t 15 min");
    expect(countdownText("2026-12-20T10:20:00Z", NOW)).toBe("20 min");
    expect(countdownText("2026-12-20T09:00:00Z", NOW)).toBeNull();
  });
});

describe("SealedCard", () => {
  it("is hidden when there is no sealed evening", () => {
    const { container } = render(<SealedCard sealed={null} now={NOW} guest={false} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the label, the countdown and three buttons while sealed", () => {
    render(<SealedCard sealed={sealed()} now={NOW} guest={false} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.getByText("Forseglet aften, tag en jakke på")).toBeInTheDocument();
    expect(screen.getByText(/2 t 15 min/)).toBeInTheDocument();
    for (const name of ["Åbn nu", "Byt", "Nej tak"]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
    expect(screen.queryByText("Secret Film")).not.toBeInTheDocument();
  });

  it.each([
    ["Åbn nu", "reveal"],
    ["Byt", "swap"],
    ["Nej tak", "veto"],
  ])("%s calls the %s endpoint for this evening", async (name, action) => {
    const onAct = vi.fn().mockResolvedValue(undefined);
    render(<SealedCard sealed={sealed()} now={NOW} guest={false} onAct={onAct} onRate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name }));
    expect(onAct).toHaveBeenCalledWith(4, action);
    await waitFor(() => expect(screen.getByRole("button", { name })).toBeEnabled());
  });

  it("disables Byt when no alternative is left", () => {
    render(<SealedCard sealed={sealed({ alternatives_left: 0 })} now={NOW} guest={false} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Byt" })).toBeDisabled();
  });

  it("says so when an action fails and keeps the buttons", async () => {
    render(<SealedCard sealed={sealed()} now={NOW} guest={false} onAct={vi.fn().mockRejectedValue(new Error("x"))} onRate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Byt" }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Byt" })).toBeInTheDocument();
  });

  it("shows title, venue, time and travel time once revealed, without buttons", () => {
    render(<SealedCard sealed={REVEALED} now={NOW} guest={false} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.getByText("Secret Film")).toBeInTheDocument();
    expect(screen.getByText(/Biografen/)).toBeInTheDocument();
    expect(screen.getByText(/25 min/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows only the label to guests, even when the hub has revealed it", () => {
    render(<SealedCard sealed={REVEALED} now={NOW} guest={true} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.getByText("Forseglet aften, tag en jakke på")).toBeInTheDocument();
    expect(screen.queryByText("Secret Film")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("SealedCard rating", () => {
  const AFTER = new Date("2026-12-20T22:00:00Z"); // the evening started 18:30 and is over

  it("asks for one to three thumbs after the evening and sends the tapped rating", async () => {
    const onRate = vi.fn().mockResolvedValue(undefined);
    render(<SealedCard sealed={REVEALED} now={AFTER} guest={false} onAct={vi.fn()} onRate={onRate} />);
    expect(screen.getByRole("button", { name: "1 tommel op" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "2 tommelfingre op" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "3 tommelfingre op" }));
    expect(onRate).toHaveBeenCalledWith(4, 3);
    await waitFor(() => expect(screen.getByRole("button", { name: "1 tommel op" })).toBeEnabled());
  });

  it("does not ask before the evening has started, or in guest mode", () => {
    const { rerender } = render(<SealedCard sealed={REVEALED} now={NOW} guest={false} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /tomm/ })).not.toBeInTheDocument();
    rerender(<SealedCard sealed={REVEALED} now={AFTER} guest={true} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /tomm/ })).not.toBeInTheDocument();
  });

  it("shows the given rating instead of the buttons once rated", () => {
    render(<SealedCard sealed={{ ...REVEALED, status: "rated", rating: 2 }} now={AFTER} guest={false} onAct={vi.fn()} onRate={vi.fn()} />);
    expect(screen.getByText(/Din bedømmelse: 👍👍/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /tomm/ })).not.toBeInTheDocument();
  });

  it("says so when rating fails and keeps the buttons", async () => {
    render(<SealedCard sealed={REVEALED} now={AFTER} guest={false} onAct={vi.fn()} onRate={vi.fn().mockRejectedValue(new Error("x"))} />);
    fireEvent.click(screen.getByRole("button", { name: "1 tommel op" }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "1 tommel op" })).toBeInTheDocument();
  });
});
