import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Horizon } from "../api/horizon";
import { HorizonNote, whenText } from "./HorizonNote";

function mem() {
  const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) };
}

function horizon(extra: Partial<Horizon> = {}): Horizon {
  return {
    next: { title: "Symfoniorkestret", date: "2026-12-11", days_until: 10, source: "calendar" },
    empty: false,
    empty_days: 14,
    calendar_stale: false,
    picks: [],
    ...extra,
  };
}

const empty = (extra: Partial<Horizon> = {}) =>
  horizon({
    next: null,
    empty: true,
    picks: [
      { id: "e1", title: "Jazz", venue: "Dokken", starts_at: "2026-12-05T19:00:00Z", ics_url: "/whats-on/e1/event.ics" },
    ],
    ...extra,
  });

describe("whenText", () => {
  it("says today, tomorrow or the date", () => {
    expect(whenText("2026-12-01", 0)).toBe("today");
    expect(whenText("2026-12-02", 1)).toBe("tomorrow");
    expect(whenText("2026-12-11", 10)).toBe("Fri 11 Dec");
  });
});

describe("HorizonNote", () => {
  it("shows the next item with days", () => {
    render(<HorizonNote horizon={horizon()} today="2026-12-01" storage={mem()} />);
    expect(screen.getByText("Next to look forward to: Fri 11 Dec, Symfoniorkestret (10 days)")).toBeInTheDocument();
  });

  it("omits the day count for today and tomorrow", () => {
    const next = { title: "Fest", date: "2026-12-02", days_until: 1, source: "calendar" };
    render(<HorizonNote horizon={horizon({ next })} today="2026-12-01" storage={mem()} />);
    expect(screen.getByText("Next to look forward to: tomorrow, Fest")).toBeInTheDocument();
  });

  it("is hidden while loading, when stale", () => {
    const a = render(<HorizonNote horizon={null} today="2026-12-01" storage={mem()} />);
    expect(a.container).toBeEmptyDOMElement();
    const b = render(<HorizonNote horizon={horizon({ calendar_stale: true })} today="2026-12-01" storage={mem()} />);
    expect(b.container).toBeEmptyDOMElement();
  });

  it("shows the empty state with picks and an ics link", () => {
    render(<HorizonNote horizon={empty()} today="2026-12-01" storage={mem()} />);
    expect(screen.getByText("Nothing to look forward to the next 14 days")).toBeInTheDocument();
    expect(screen.getByText("Jazz")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add to calendar" })).toHaveAttribute("href", "/whats-on/e1/event.ics");
  });

  it("dismisses for the day only", () => {
    const storage = mem();
    const first = render(<HorizonNote horizon={empty()} today="2026-12-01" storage={storage} />);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(first.container).toBeEmptyDOMElement();
    first.unmount();
    const same = render(<HorizonNote horizon={empty()} today="2026-12-01" storage={storage} />);
    expect(same.container).toBeEmptyDOMElement();
    same.unmount();
    render(<HorizonNote horizon={empty()} today="2026-12-02" storage={storage} />);
    expect(screen.getByText("Nothing to look forward to the next 14 days")).toBeInTheDocument();
  });
});
