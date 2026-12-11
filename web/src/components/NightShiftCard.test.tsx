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
  it("renders nothing without data or when nothing is new", () => {
    const { container, rerender } = render(<NightShiftCard data={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<NightShiftCard data={EMPTY} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is collapsed with a one-line summary", () => {
    render(<NightShiftCard data={DATA} />);
    const toggle = screen.getByRole("button", { name: "While you were away: 3 merged, 2 new records, 1 hiccup" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Shipped")).toBeNull();
  });

  it("expands into groups with links only for registered pages, and stores last seen", async () => {
    render(<NightShiftCard data={DATA} />);
    expect(readLastSeen()).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /While you were away/ }));
    expect(readLastSeen()).toBe("2026-11-30T07:00:00Z");
    for (const g of ["Shipped", "New", "Hiccups"]) expect(screen.getByRole("heading", { name: g })).toBeVisible();
    expect(screen.getByRole("link", { name: "Films" })).toHaveAttribute("href", "#/s/films");
    expect(screen.queryByRole("link", { name: "gcal" })).toBeNull();
    expect(screen.getByText(/#1 One/)).toBeVisible();
    expect(screen.getByText(/is failing/)).toBeVisible();
  });

  it("stays short however many kinds of records arrived", () => {
    const many = { ...EMPTY, newRecords: [
      { page: "films", kind: "showing", count: 1200 },
      { page: "films", kind: "snapshots", count: 300 },
      { page: "gcal", kind: "events", count: 2082 },
    ] };
    render(<NightShiftCard data={many} />);
    expect(screen.getByRole("button", { name: "While you were away: 3,582 new records in 2 sources" })).toBeInTheDocument();
  });

  it("lists new records once per source", async () => {
    const many = { ...EMPTY, newRecords: [
      { page: "films", kind: "showing", count: 5 },
      { page: "films", kind: "snapshots", count: 3 },
    ] };
    render(<NightShiftCard data={many} />);
    await userEvent.click(screen.getByRole("button", { name: /While you were away/ }));
    expect(screen.getByRole("listitem")).toHaveTextContent("Films: 8 new records");
    expect(screen.getAllByRole("link", { name: "Films" })).toHaveLength(1);
  });

  it("lists quiet field failures under Hiccups", async () => {
    const text = "garmin: resting_hr empty for 3 days, was 97% filled";
    render(<NightShiftCard data={{ ...EMPTY, fieldWarnings: [text] }} />);
    await userEvent.click(screen.getByRole("button", { name: "While you were away: 1 hiccup" }));
    expect(screen.getByRole("heading", { name: "Hiccups" })).toBeVisible();
    expect(screen.getByText(text)).toBeVisible();
  });

  it("dismissing hides the card and stores last seen", async () => {
    const { container } = render(<NightShiftCard data={DATA} />);
    await userEvent.click(screen.getByRole("button", { name: /While you were away/ }));
    localStorage.clear();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(container).toBeEmptyDOMElement();
    expect(readLastSeen()).toBe("2026-11-30T07:00:00Z");
  });

  it("leaves out groups switched off in the settings", () => {
    localStorage.setItem("night-shift-hidden", JSON.stringify(["shipped", "hiccups"]));
    render(<NightShiftCard data={DATA} />);
    expect(screen.getByRole("button", { name: "While you were away: 2 new records" })).toBeInTheDocument();
  });

  it("is hidden when everything is switched off, and links to the settings when open", async () => {
    render(<NightShiftCard data={DATA} />);
    await userEvent.click(screen.getByRole("button", { name: /While you were away/ }));
    expect(screen.getByRole("link", { name: "Choose what to show" })).toHaveAttribute("href", "#/away");
  });
});
