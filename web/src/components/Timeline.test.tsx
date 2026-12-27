import { readFileSync } from "node:fs";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { DayItem } from "../api/today";
import { Timeline } from "./Timeline";

const NOW = new Date("2026-11-23T18:42:00Z"); // 19:42 in Copenhagen

function item(extra: Partial<DayItem> & Pick<DayItem, "id" | "title">): DayItem {
  return {
    kind: "event",
    group: "timed",
    start: null,
    end: null,
    priority: null,
    state: null,
    ...extra,
  };
}

const standup = item({
  id: "standup",
  title: "Standup",
  start: "2026-11-23T09:00:00+01:00",
  end: "2026-11-23T09:30:00+01:00",
  state: "ended",
});
const dinner = item({
  id: "dinner",
  title: "Dinner",
  start: "2026-11-23T19:00:00+01:00",
  end: "2026-11-23T20:00:00+01:00",
  state: "current",
});
const padel = item({
  id: "padel",
  title: "Padel",
  start: "2026-11-23T20:30:00+01:00",
  end: "2026-11-23T21:30:00+01:00",
  state: "upcoming",
});
const call = item({
  id: "call",
  kind: "task",
  title: "Call mum",
  start: "2026-11-23T21:00:00+01:00",
  priority: 4,
  state: "upcoming",
});
const holiday = item({ id: "holiday", title: "Holiday", group: "all_day", start: "2026-11-23", end: "2026-11-24" });
const bill = item({ id: "bill", kind: "task", title: "Pay bill", group: "overdue", start: "2026-11-20", priority: 3 });
const train = item({ id: "train", kind: "task", title: "Book train", group: "anytime", start: "2026-11-23", priority: 1 });

function titles(): string[] {
  return screen.getAllByRole("listitem").map((li) => li.getAttribute("data-title") ?? "").filter(Boolean);
}

describe("Timeline", () => {
  it("renders the items in the order the hub gave them, never re-sorted", () => {
    render(<Timeline items={[padel, standup, bill, train, holiday, call]} now={NOW} showNow={false} />);
    expect(titles()).toEqual(["Padel", "Standup", "Pay bill", "Book train", "Holiday", "Call mum"]);
  });

  it("labels the groups: overdue, all day and the anytime divider", () => {
    render(<Timeline items={[bill, holiday, dinner, train]} now={NOW} showNow={false} />);
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("All day")).toBeInTheDocument();
    expect(screen.getByText("Anytime")).toBeInTheDocument();
  });

  it("shows start and end for an event, only the time for a task, the due day for overdue", () => {
    render(<Timeline items={[bill, padel, call]} now={NOW} showNow={false} />);
    expect(screen.getByText("20:30–21:30")).toBeInTheDocument();
    expect(screen.getByText("21:00")).toBeInTheDocument();
    expect(screen.getByText("20 Nov")).toBeInTheDocument();
  });

  it("works out ended / current / upcoming from the clock, not from the hub's older answer", () => {
    render(<Timeline items={[standup, dinner, padel]} now={NOW} showNow />);
    const state = (title: string) =>
      screen.getByText(title).closest("li")?.getAttribute("data-state");
    expect(state("Standup")).toBe("ended");
    expect(state("Dinner")).toBe("current");
    expect(state("Padel")).toBe("upcoming");

    // an hour on, the hub has not refetched yet, but the clock says the dinner is over
    const later = new Date("2026-11-23T19:42:00Z");
    render(<Timeline items={[dinner]} now={later} showNow />);
    expect(screen.getAllByText("Dinner")[1]?.closest("li")?.getAttribute("data-state")).toBe("ended");
  });

  it("puts the now marker between the last started and the next item", () => {
    render(<Timeline items={[standup, dinner, padel, call]} now={NOW} showNow />);
    const rows = screen.getAllByRole("listitem").map((li) => li.getAttribute("data-title") ?? li.getAttribute("data-kind"));
    expect(rows.indexOf("now")).toBe(rows.indexOf("Dinner") + 1);
    expect(rows.indexOf("now")).toBe(rows.indexOf("Padel") - 1);
    expect(screen.getByText(/^\w{3} \d{1,2} \w{3} · \d\d:\d\d$/)).toBeInTheDocument();
  });

  it("shows the date and the time on the now line", () => {
    render(<Timeline items={[dinner, padel]} now={NOW} showNow />);
    // NOW is 19:42 on Monday 23 November in Copenhagen; the test machine's own zone may differ
    const label = document.querySelector('[data-kind="now"]')!.textContent ?? "";
    const local = new Date(NOW);
    const hh = String(local.getHours()).padStart(2, "0");
    const mm = String(local.getMinutes()).padStart(2, "0");
    expect(label.endsWith(` · ${hh}:${mm}`) && !/now/i.test(label)).toBe(true);
    expect(label).toMatch(/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) · /);
    expect(screen.queryByText(/now/i)).toBeNull();
  });

  it("uses the viewer's date, so the label is right just after midnight too", () => {
    const afterMidnight = new Date(2026, 10, 24, 0, 5);
    render(<Timeline items={[item({ id: "x", title: "Night", start: "2026-11-24T00:30:00+01:00" })]} now={afterMidnight} showNow />);
    expect(screen.getByText("Tue 24 Nov · 00:05")).toBeInTheDocument();
  });

  it("puts the marker first before the day starts and last after it has ended", () => {
    const early = new Date("2026-11-23T06:00:00Z"); // 07:00
    const { unmount } = render(<Timeline items={[standup, padel]} now={early} showNow />);
    let rows = screen.getAllByRole("listitem").map((li) => li.getAttribute("data-title") ?? li.getAttribute("data-kind"));
    expect(rows).toEqual(["now", "Standup", "Padel"]);
    unmount();

    const late = new Date("2026-11-23T23:00:00Z"); // midnight
    render(<Timeline items={[standup, padel]} now={late} showNow />);
    rows = screen.getAllByRole("listitem").map((li) => li.getAttribute("data-title") ?? li.getAttribute("data-kind"));
    expect(rows).toEqual(["Standup", "Padel", "now"]);
  });

  it("moves the marker with the clock without any new data", () => {
    const items = [standup, dinner, padel];
    const { rerender } = render(<Timeline items={items} now={NOW} showNow />);
    const position = () =>
      screen.getAllByRole("listitem").findIndex((li) => li.getAttribute("data-kind") === "now");
    const before = position();
    rerender(<Timeline items={items} now={new Date("2026-11-23T20:00:00Z")} showNow />);
    expect(position()).toBeGreaterThan(before);
  });

  it("shows no marker on another day", () => {
    render(<Timeline items={[standup, padel]} now={NOW} showNow={false} />);
    expect(document.querySelector('[data-kind="now"]')).toBeNull();
  });

  describe("without timed items the marker still shows", () => {
    function order(): string[] {
      return screen.getAllByRole("listitem").map((li) => li.getAttribute("data-title") ?? li.getAttribute("data-kind") ?? "");
    }

    it("after overdue and all-day items and before the anytime tasks", () => {
      render(<Timeline items={[bill, holiday, train]} now={NOW} showNow />);
      expect(order()).toEqual(["label", "Pay bill", "label", "Holiday", "now", "label", "Book train"]);
    });

    it("last when there are only overdue items", () => {
      render(<Timeline items={[bill]} now={NOW} showNow />);
      expect(order()).toEqual(["label", "Pay bill", "now"]);
    });

    it("first when there are only anytime tasks", () => {
      render(<Timeline items={[train]} now={NOW} showNow />);
      expect(order()).toEqual(["now", "label", "Book train"]);
    });

    it("alone when the day is empty", () => {
      render(<Timeline items={[]} now={NOW} showNow />);
      expect(order()).toEqual(["now"]);
      expect(screen.getByText(/ · \d\d:\d\d$/)).toBeInTheDocument();
    });

    it("but never on another day, even when empty", () => {
      render(<Timeline items={[bill, train]} now={NOW} showNow={false} />);
      expect(document.querySelector('[data-kind="now"]')).toBeNull();
    });
  });

  it("marks urgent and high priority tasks and leaves normal ones plain", () => {
    render(<Timeline items={[call, bill, train]} now={NOW} showNow={false} />);
    expect(within(screen.getByText("Call mum").closest("li")!).getByLabelText("Urgent")).toBeInTheDocument();
    expect(within(screen.getByText("Pay bill").closest("li")!).getByLabelText("High priority")).toBeInTheDocument();
    expect(within(screen.getByText("Book train").closest("li")!).queryByLabelText(/priority|Urgent/)).toBeNull();
  });

  it("is read-only: no buttons, links or inputs yet", () => {
    render(<Timeline items={[padel, call, bill]} now={NOW} showNow />);
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryAllByRole("link")).toHaveLength(0);
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
  });

  it("copes with an item whose time cannot be read: still listed, no crash", () => {
    render(<Timeline items={[item({ id: "x", title: "Odd", start: "garbage", end: null })]} now={NOW} showNow />);
    expect(screen.getByText("Odd")).toBeInTheDocument();
  });

  it("draws the now line through its label: a flex row with a line before and after (CSS contract)", () => {
    const css = readFileSync("src/styles.css", "utf8");
    expect(css).toMatch(/\.tl-now\s*\{[^}]*display:\s*flex/);
    expect(css).toMatch(/\.tl-now::before[^{]*\{[^}]*height:\s*2px/);
    expect(css).toMatch(/\.tl-now::after[^{]*\{[^}]*flex:\s*1/);
    expect(css).not.toMatch(/\.tl-now\s*\{[^}]*border-top/); // the old line sat above the label
  });

  it("lets long titles wrap instead of breaking the layout (CSS contract)", () => {
    const css = readFileSync("src/styles.css", "utf8") // vitest runs from web/;
    expect(css).toMatch(/\.tl-title[^}]*overflow-wrap:\s*anywhere/);
  });
});

describe("Timeline hub-made tasks", () => {
  it("marks a task the hub made and leaves other tasks plain", () => {
    render(
      <Timeline
        items={[
          item({ id: "h", kind: "task", title: "Renew loan", group: "anytime", start: "2026-11-23", priority: 1, hub: true }),
          item({ id: "m", kind: "task", title: "My task", group: "anytime", start: "2026-11-23", priority: 1 }),
        ]}
        now={NOW}
        showNow={false}
      />,
    );
    expect(screen.getAllByLabelText("Made by the hub")).toHaveLength(1);
    expect(screen.getByText("Renew loan").closest("li")).toContainElement(screen.getByLabelText("Made by the hub"));
  });
});

describe("Timeline pencilled blocks", () => {
  const block = {
    task_id: "t1",
    title: "Write report",
    start: "2026-11-23T19:30:00+01:00",
    end: "2026-11-23T20:15:00+01:00",
  };

  it("renders one dim line per block, in time order between timed items", () => {
    render(
      <Timeline
        items={[standup, dinner, padel]}
        now={NOW}
        showNow={false}
        pencilled={[block]}
      />,
    );
    const rows = screen.getAllByRole("listitem");
    expect(rows.map((r) => r.getAttribute("data-title"))).toEqual([
      "Standup",
      "Dinner",
      "Write report",
      "Padel",
    ]);
    const line = rows[2]!;
    expect(line).toHaveAttribute("data-kind", "pencilled");
    expect(within(line).getByText("Pencilled: Write report")).toBeInTheDocument();
    expect(within(line).getByText("19:30–20:15")).toBeInTheDocument();
    expect(within(line).queryByRole("button")).toBeNull();
  });

  it("shows nothing extra without blocks", () => {
    render(<Timeline items={[standup]} now={NOW} showNow={false} pencilled={[]} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.queryByText(/Pencilled/)).toBeNull();
  });
});

describe("Timeline homework mark", () => {
  it("shows 'lektie klar' linking to the task only when the answer is ready", () => {
    render(
      <Timeline
        items={[
          item({ id: "7", kind: "task", title: "Find tyres", group: "anytime", start: "2026-11-23", priority: 1, homework_ready: true }),
          item({ id: "8", kind: "task", title: "My task", group: "anytime", start: "2026-11-23", priority: 1 }),
        ]}
        now={NOW}
        showNow={false}
      />,
    );
    const link = screen.getByRole("link", { name: "Homework ready: Find tyres" });
    expect(link).toHaveTextContent("lektie klar");
    expect(link).toHaveAttribute("href", "https://todoist.com/showTask?id=7");
    expect(screen.getAllByText("lektie klar")).toHaveLength(1);
  });
});
