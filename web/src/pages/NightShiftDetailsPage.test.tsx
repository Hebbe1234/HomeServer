import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import type { NightShift } from "../api/nightShift";
import { NightShiftDetails as NightShiftDetailsPage } from "./NightShiftDetailsPage";
import { clearSourcePages, registerSourcePage } from "./registry";

beforeEach(() => {
  localStorage.clear();
  clearSourcePages();
  registerSourcePage({ id: "films", label: "Films", Page: () => null });
});

const DATA: NightShift = {
  since: "2026-11-29T07:00:00Z",
  until: "2026-11-30T07:00:00Z",
  shipped: [{ kind: "pr", number: 1, title: "One", at: "x", page: "github" }],
  newRecords: [
    { page: "films", kind: "showing", count: 5 },
    { page: "films", kind: "snapshots", count: 3 },
  ],
  hiccups: [{ page: "gcal", error: "boom", recovered: false }],
  fieldWarnings: [],
};

describe("NightShiftDetailsPage", () => {
  it("shows every group, with new records once per source and their kinds", () => {
    render(<NightShiftDetailsPage data={DATA} />);
    for (const g of ["Shipped", "New records", "Hiccups"]) expect(screen.getByRole("heading", { name: g })).toBeVisible();
    expect(screen.getByText(/#1 One/)).toBeVisible();
    expect(screen.getAllByRole("link", { name: "Films" })).toHaveLength(1);
    expect(screen.getByText(/8 new/)).toBeVisible();
    expect(screen.getByText(/showing 5, snapshots 3/)).toBeVisible();
    expect(screen.getByText(/is failing/)).toBeVisible();
  });

  it("says so when nothing happened, and while loading", () => {
    const { rerender } = render(<NightShiftDetailsPage data={null} />);
    expect(screen.getByText("Loading…")).toBeVisible();
    rerender(<NightShiftDetailsPage data={{ ...DATA, shipped: [], newRecords: [], hiccups: [] }} />);
    expect(screen.getByText("Nothing new since you were last here.")).toBeVisible();
  });
});
