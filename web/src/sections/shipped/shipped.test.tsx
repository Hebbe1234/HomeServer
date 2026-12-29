import { screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { showSections } from "../showSections";
import { docOf, fakeHub, hubDoc, json, place, renderWith, settle } from "../testHub";
import { shippedCatalog } from "./catalog";
import { ShippedRoom } from "./ShippedRoom";

const item = (area: string, sentence: string, link: string | null = null, plain?: string) => ({ area, sentence, link, plain });
let weeks: unknown[];

async function load(run: Promise<unknown>) {
  await run;
  for (let i = 0; i < 4; i++) await settle();
}

async function page(status = 200) {
  const doc = docOf({ shipped: [place("shipped-log")] });
  doc.pages.push({ id: "shipped", label: "Shipped", button: false, custom: false });
  fakeHub({ "/ui/layout": hubDoc(doc), "/shipped/history": () => json({ weeks }, status) });
  await load(renderWith(shippedCatalog, <ShippedRoom />));
}

beforeEach(() => {
  weeks = [
    { week: "2026-W52", items: [item("Fuel", "Fuel: cheaper", "#/s/fuel"), item("Moot", "Moot detector", null, "Asks which to-dos to drop.")] },
    { week: "2026-W51", items: [] },
    { week: "2026-W50", items: [item("Old", "Old: thing")] },
  ];
  fakeHub({ "/shipped/history": () => json({ weeks }) });
});
afterEach(() => vi.unstubAllGlobals());

describe("the shipped log page", () => {
  it("lists every week with its sentences and links", async () => {
    await page();
    expect(screen.getByRole("heading", { name: "Shipped log" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Fuel: cheaper" })).toHaveAttribute("href", "#/s/fuel");
    for (const n of [52, 51, 50]) expect(screen.getByRole("heading", { name: `Week ${n}, 2026` })).toBeInTheDocument();
    expect(screen.getByText("Nothing new that week")).toBeInTheDocument();
    expect(screen.getByText("Asks which to-dos to drop.")).toBeInTheDocument();
    expect(screen.queryByText("Moot detector")).toBeNull();
  });

  it("says so when there are no weeks", async () => {
    weeks = [];
    await page();
    expect(screen.getByText("No finished weeks yet")).toBeInTheDocument();
  });

  it("says so when the hub cannot be reached", async () => {
    await page(500);
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Shipped log");
    expect(screen.queryByText("No finished weeks yet")).toBeNull();
  });
});

describe("shipped log views", () => {
  it("names the week and counts in a mini", async () => {
    await load(showSections(shippedCatalog, ["shipped-log"], { view: "mini" }));
    const mini = screen.getByRole("region", { name: "Shipped log" });
    expect(mini).toHaveTextContent("Week 52, 2026");
    expect(mini).toHaveTextContent("2 areas updated");
  });

  it("uses one for one", async () => {
    weeks = [{ week: "2026-W52", items: [item("Fuel", "Fuel: cheaper")] }];
    await load(showSections(shippedCatalog, ["shipped-log"], { view: "mini" }));
    expect(screen.getByText("1 area updated")).toBeInTheDocument();
  });

  it("shows the last two weeks and a link in medium", async () => {
    await load(showSections(shippedCatalog, ["shipped-log"], { view: "medium" }));
    expect(screen.getByRole("heading", { name: "Week 51, 2026" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Week 50, 2026" })).toBeNull();
    expect(screen.getByRole("link", { name: "All weeks" })).toHaveAttribute("href", "#/shipped");
  });

  it("draws nothing without weeks, and a word with Always show", async () => {
    weeks = [];
    await load(showSections(shippedCatalog, ["shipped-log"], { always: true }));
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("is public and named apart from this week's", () => {
    expect(shippedCatalog[0]).toMatchObject({ id: "shipped-log", label: "Shipped log, all weeks", private: false });
  });
});
