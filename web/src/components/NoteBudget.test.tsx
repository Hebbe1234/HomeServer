import { fireEvent, render, renderHook, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { CardEngagement, Engagement } from "../api/uiEngagement";
import { foldedNotes, NoteBudget, useNoteBudget, type BudgetNote } from "./NoteBudget";

function card(id: string, views: number, actions: number, extra: Partial<CardEngagement> = {}): CardEngagement {
  return {
    card: id,
    views,
    actions,
    action_rate: views ? actions / views : 0,
    first_seen: "2026-01-01",
    protected: false,
    dead: false,
    retired: false,
    ...extra,
  };
}

function engagement(cards: CardEngagement[], extra: Partial<Engagement> = {}): Engagement {
  return {
    window_days: 28,
    min_views: 20,
    grace_days: 14,
    cards,
    dead: [],
    retired: [],
    collapse_enabled: true,
    note_budget: 3,
    ...extra,
  };
}

const note = (id: string, extra: Partial<BudgetNote> = {}): BudgetNote => ({ id, present: true, ...extra });
const ids = ["a", "b", "c", "d", "e"];

describe("foldedNotes errata weight", () => {
  it("lets a poor hit rate break a near tie but never take more than 10 % of the score", () => {
    const wrong = card("a", 30, 10, { claim_hit_rate: 0 });
    const right = card("b", 30, 10, { claim_hit_rate: 1 });
    expect([...foldedNotes([note("a"), note("b")], engagement([wrong, right]), 1)]).toEqual(["a"]);
    // A note with a 20 % better action rate keeps its place even with every claim wrong.
    const better = card("c", 30, 12, { claim_hit_rate: 0 });
    const worse = card("d", 30, 10, { claim_hit_rate: 1 });
    expect([...foldedNotes([note("c"), note("d")], engagement([better, worse]), 1)]).toEqual(["d"]);
  });

  it("is unchanged without a hit rate", () => {
    const a = card("a", 30, 10);
    const b = card("b", 30, 11);
    expect([...foldedNotes([note("a"), note("b")], engagement([a, b]), 1)]).toEqual(["a"]);
  });
});

describe("foldedNotes", () => {
  const cards = [card("a", 30, 1), card("b", 30, 20), card("c", 30, 10), card("d", 30, 0), card("e", 30, 5)];

  it("keeps the budget best by action rate and folds the rest", () => {
    const folded = foldedNotes(ids.map((i) => note(i)), engagement(cards));
    expect([...folded].sort()).toEqual(["a", "d"]); // b, c, e stay
  });

  it("never folds protected or urgent notes, and they take no budget", () => {
    const withProtected = [...cards, card("library", 30, 0, { protected: true })];
    const list = [...ids.map((i) => note(i)), note("library"), note("welfare", { urgent: true })];
    const folded = foldedNotes(list, engagement(withProtected));
    expect(folded.has("library")).toBe(false);
    expect(folded.has("welfare")).toBe(false);
    expect([...folded].sort()).toEqual(["a", "d"]);
  });

  it("treats new cards as neutral, ahead of poor ones and behind strong ones", () => {
    const c = [card("a", 30, 0), card("b", 30, 30), card("c", 30, 6)];
    const list = [note("a"), note("fresh"), note("b"), note("c")];
    const folded = foldedNotes(list, engagement(c), 2);
    expect([...folded].sort()).toEqual(["a", "c"]); // neutral is the mean (0.4): above c (0.2), below b (1)
  });

  it("ignores absent notes", () => {
    const list = [note("a", { present: false }), note("b"), note("c"), note("d")];
    expect(foldedNotes(list, engagement(cards)).size).toBe(0);
  });
});

describe("useNoteBudget", () => {
  const cards = [card("a", 30, 1), card("b", 30, 20), card("c", 30, 10), card("d", 30, 0)];
  const list = ["a", "b", "c", "d"].map((i) => note(i));

  it("is a no-op while the flag is off or the data has not arrived", () => {
    const off = renderHook(() => useNoteBudget(list, engagement(cards, { collapse_enabled: false })));
    expect(list.every((n) => off.result.current.show(n.id))).toBe(true);
    expect(off.result.current.hidden).toBe(0);
    const none = renderHook(() => useNoteBudget(list, null));
    expect(none.result.current.show("a")).toBe(true);
  });

  it("hides retired cards entirely, but not protected ones", () => {
    const e = engagement(cards, { retired: ["b", "library"], note_budget: 9 });
    const { result } = renderHook(() => useNoteBudget([...list, note("library")], e));
    expect(result.current.show("b")).toBe(false);
    expect(result.current.show("library")).toBe(true);
    expect(result.current.hidden).toBe(0);
  });

  it("folds behind More and reveals on toggle", () => {
    const e = engagement(cards, { note_budget: 2 });
    function Probe() {
      const budget = useNoteBudget(list, e);
      return (
        <>
          {list.filter((n) => budget.show(n.id)).map((n) => (
            <p key={n.id}>{`note-${n.id}`}</p>
          ))}
          <NoteBudget budget={budget} />
        </>
      );
    }
    render(<Probe />);
    expect(screen.getAllByText(/^note-/)).toHaveLength(2);
    expect(screen.queryByText("note-d")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More (2)" }));
    expect(screen.getAllByText(/^note-/)).toHaveLength(4);
    fireEvent.click(screen.getByRole("button", { name: "Fewer" }));
    expect(screen.getAllByText(/^note-/)).toHaveLength(2);
  });
});

describe("NoteBudget", () => {
  it("renders nothing when nothing is folded", () => {
    const { container } = render(
      <NoteBudget budget={{ show: () => true, hidden: 0, expanded: false, toggle: () => {} }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
