import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { DayItem } from "../api/today";
import { TomorrowPreview } from "./TomorrowPreview";

function item(extra: Partial<DayItem> & Pick<DayItem, "id" | "title">): DayItem {
  return { kind: "event", group: "timed", start: null, end: null, priority: null, state: null, ...extra };
}

describe("TomorrowPreview", () => {
  it("lists the items under a Tomorrow heading with their times", () => {
    render(
      <TomorrowPreview
        items={[
          item({ id: "a", title: "Dentist", start: "2026-11-24T09:15:00+01:00" }),
          item({ id: "b", title: "Holiday", group: "all_day", start: "2026-11-24" }),
          item({ id: "c", kind: "task", title: "Renew loans", group: "anytime", start: "2026-11-24" }),
        ]}
      />,
    );
    expect(screen.getByRole("heading", { name: "Tomorrow" })).toBeInTheDocument();
    expect(screen.getByText("09:15")).toBeInTheDocument();
    expect(screen.getByText("Dentist")).toBeInTheDocument();
    expect(screen.getByText("All day")).toBeInTheDocument();
    expect(screen.getByText("Renew loans")).toBeInTheDocument();
    expect(screen.getByText("Anytime")).toBeInTheDocument(); // a task without a time
  });

  it("fills the time column for every row, so rows line up", () => {
    render(
      <TomorrowPreview
        items={[
          item({ id: "a", title: "Dentist", start: "2026-11-24T09:15:00+01:00" }),
          item({ id: "b", kind: "task", title: "Pay bill", group: "anytime", start: "2026-11-24" }),
          item({ id: "c", kind: "task", title: "Call mum", group: "anytime", start: "2026-11-24" }),
        ]}
      />,
    );
    const columns = screen.getAllByRole("listitem").map((li) => li.querySelector(".tl-when")?.textContent);
    expect(columns).toEqual(["09:15", "Anytime", "Anytime"]);
  });

  it("shows at most three items", () => {
    const items = ["a", "b", "c", "d"].map((id) => item({ id, title: `Item ${id}` }));
    render(<TomorrowPreview items={items} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByText("Item d")).toBeNull();
  });

  it("renders nothing when there is nothing for tomorrow", () => {
    const { container } = render(<TomorrowPreview items={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
