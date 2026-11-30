import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { QuestItem, QuestState } from "../api/quest";
import { QuestCard } from "./QuestCard";

afterEach(() => vi.unstubAllGlobals());

function item(extra: Partial<QuestItem> = {}): QuestItem {
  return {
    id: 7,
    status: "proposed",
    title: "Dune",
    kind: "film",
    venue: "Biffen",
    starts_at: "2026-12-06T18:00:00+00:00",
    ends_at: null,
    url: null,
    price: null,
    reasons: ["Fits Saturday evening", "You liked sci-fi"],
    can_swap: true,
    ...extra,
  };
}

const PROPOSED: QuestState = {
  quest: item(),
  alternative: item({ id: null, status: null, title: "Jazz Night" }),
  reason: null,
};

function serve(body: QuestState, status = 200) {
  const mock = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("QuestCard", () => {
  it("is hidden without a quest or when it is over", () => {
    const { container, rerender } = render(<QuestCard state={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<QuestCard state={{ quest: null, alternative: null, reason: "nothing fits" }} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<QuestCard state={{ quest: item({ status: "expired" }), alternative: null, reason: null }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the pick, its reasons and the alternative", () => {
    render(<QuestCard state={PROPOSED} />);
    expect(screen.getByText("Dune")).toBeVisible();
    expect(screen.getByText(/Fits Saturday evening/)).toBeVisible();
    expect(screen.getByText(/Or: Jazz Night/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Swap" })).toBeVisible();
  });

  it("hides Swap once the period's swap is used", () => {
    render(<QuestCard state={{ ...PROPOSED, quest: item({ can_swap: false }) }} />);
    expect(screen.queryByRole("button", { name: "Swap" })).toBeNull();
  });

  it("accepts, then shows the date and a Went tap, then stamps", async () => {
    const mock = serve({ ...PROPOSED, quest: item({ status: "accepted" }), alternative: null });
    render(<QuestCard state={PROPOSED} />);
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(await screen.findByRole("button", { name: "Went" })).toBeVisible();
    expect(mock).toHaveBeenCalledWith("/quest/7/accept", expect.objectContaining({ method: "POST" }));
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();

    serve({ quest: item({ status: "went" }), alternative: null, reason: null });
    await userEvent.click(screen.getByRole("button", { name: "Went" }));
    expect(await screen.findByText(/Stamped/)).toBeVisible();
  });

  it("swaps to the alternative", async () => {
    const mock = serve({
      quest: item({ id: 8, title: "Jazz Night", can_swap: false }),
      alternative: null,
      reason: null,
    });
    render(<QuestCard state={PROPOSED} />);
    await userEvent.click(screen.getByRole("button", { name: "Swap" }));
    await waitFor(() => expect(screen.getByText("Jazz Night")).toBeVisible());
    expect(mock).toHaveBeenCalledWith("/quest/7/swap", expect.anything());
    expect(screen.queryByRole("button", { name: "Swap" })).toBeNull();
  });

  it("keeps the card and says so when the hub fails", async () => {
    serve(PROPOSED, 502);
    render(<QuestCard state={PROPOSED} />);
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not reach/);
    expect(screen.getByRole("button", { name: "Accept" })).toBeEnabled();
  });
});
