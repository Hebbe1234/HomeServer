import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { NightShift } from "../api/nightShift";
import { readLastSeen } from "../api/nightShift";
import { clearSourcePages, registerSourcePage } from "../pages/registry";
import { NightShiftCard } from "./NightShiftCard";

beforeEach(() => {
  localStorage.clear();
  clearSourcePages();
  registerSourcePage({ id: "films", label: "Films", Page: () => null });
});

const EMPTY: NightShift = { since: "a", until: "2026-11-30T07:00:00Z", shipped: [], newRecords: [], hiccups: [], fieldWarnings: [] };
const DATA: NightShift = {
  ...EMPTY,
  shipped: [
    { kind: "pr", number: 1, title: "One", at: "x", page: "github" },
    { kind: "pr", number: 2, title: "Two", at: "x", page: "github" },
    { kind: "issue", number: 3, title: "Three", at: "x", page: "github" },
  ],
  newRecords: [{ page: "films", kind: "showing", count: 2 }],
  hiccups: [{ page: "gcal", error: "boom", recovered: false }],
  fieldWarnings: [],
};

describe("NightShiftCard", () => {
  it("renders nothing without data or when nothing needs attention", () => {
    const { container, rerender } = render(<NightShiftCard data={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<NightShiftCard data={EMPTY} />);
    expect(container).toBeEmptyDOMElement();
    // New records alone are not worth a line on the Day screen.
    rerender(<NightShiftCard data={{ ...EMPTY, newRecords: [{ page: "films", kind: "showing", count: 900 }] }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is one short line: merged and hiccups only, never record counts", () => {
    render(<NightShiftCard data={DATA} />);
    expect(screen.getByText("While you were away: 3 merged, 1 hiccup")).toBeVisible();
    expect(screen.queryByText(/new record/)).toBeNull();
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("links to the details page", () => {
    render(<NightShiftCard data={DATA} />);
    expect(screen.getByRole("link", { name: "Details" })).toHaveAttribute("href", "#/away/details");
  });

  it("dismissing hides the card and stores last seen", async () => {
    const { container } = render(<NightShiftCard data={DATA} />);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(container).toBeEmptyDOMElement();
    expect(readLastSeen()).toBe("2026-11-30T07:00:00Z");
  });

  it("leaves out groups switched off in the settings", () => {
    localStorage.setItem("night-shift-hidden", JSON.stringify(["shipped"]));
    render(<NightShiftCard data={DATA} />);
    expect(screen.getByText("While you were away: 1 hiccup")).toBeVisible();
  });
});
