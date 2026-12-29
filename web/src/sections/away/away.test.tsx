import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetSession } from "../../api/awaySession";
import { readLastSeen } from "../../api/nightShift";
import { setHidden } from "../../api/nightShiftPrefs";
import { clearSourcePages, registerSourcePage } from "../../pages/registry";
import { showSections } from "../showSections";
import { docOf, fakeHub, hubDoc, json, place, renderWith, settle } from "../testHub";
import { upkeepCatalog } from "../upkeep/catalog";
import { resetHandled } from "../upkeep/handled";
import { Area } from "../Area";
import { PageData } from "../PageData";
import { awayCatalog } from "./catalog";
import { AwayDetailsRoom, AwaySettingsRoom } from "./AwayRooms";

const DETAILS = ["away-shipped", "away-records", "away-hiccups"];
let body: Record<string, unknown>;

async function load(run: Promise<unknown>) {
  await run;
  for (let i = 0; i < 4; i++) await settle();
}

async function page(id: "away" | "away-details", ids: string[], extra: Parameters<typeof fakeHub>[0] = {}) {
  const doc = docOf({ [id]: ids.map((s) => place(s)) });
  doc.pages.push({ id, label: id === "away" ? "Night shift" : "While you were away", button: false, custom: false });
  fakeHub({ "/ui/layout": hubDoc(doc), "/night-shift": () => json(body), ...extra });
  await load(renderWith(awayCatalog, id === "away" ? <AwaySettingsRoom /> : <AwayDetailsRoom />));
}

beforeEach(() => {
  localStorage.clear();
  resetSession();
  resetHandled();
  clearSourcePages();
  registerSourcePage({ id: "films", label: "Films", Page: () => null });
  body = {
    since: "2026-11-29T07:00:00Z",
    until: "2026-11-30T07:00:00Z",
    shipped: [{ kind: "pr", number: 1, title: "One", at: "x", page: "github" }],
    new_records: [
      { page: "films", kind: "showing", count: 5 },
      { page: "films", kind: "snapshots", count: 3 },
    ],
    failing: [{ page: "gcal", error: "boom" }],
  };
  fakeHub({ "/night-shift": () => json(body) });
});
afterEach(() => vi.unstubAllGlobals());

describe("the While you were away page", () => {
  it("shows every group, marks as seen and ends with the choice and the total", async () => {
    await page("away-details", DETAILS);
    expect(screen.getByRole("heading", { level: 1, name: "While you were away" })).toBeInTheDocument();
    for (const g of ["Shipped", "New records", "Hiccups"]) expect(screen.getByRole("heading", { name: g })).toBeInTheDocument();
    expect(screen.getByText(/#1 One/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Films" })).toHaveLength(1);
    expect(screen.getByText(/showing 5, snapshots 3/)).toBeInTheDocument();
    expect(screen.getByText(/is failing/)).toBeInTheDocument();
    const footer = screen.getByRole("link", { name: "Choose what to show" }).closest("p")!;
    expect(footer).toHaveTextContent("· 8 records in total");
    expect(footer.parentElement!.lastElementChild).toBe(footer);
    expect(readLastSeen()).toBe("2026-11-30T07:00:00Z");
  });

  it("only its own page marks as seen", async () => {
    fakeHub({
      "/ui/layout": hubDoc(docOf({ home: DETAILS.map((id) => place(id)) })),
      "/night-shift": () => json(body),
    });
    await load(
      renderWith(
        awayCatalog,
        <PageData needsToday={false}>
          <Area area="home" />
        </PageData>,
      ),
    );
    expect(screen.getByText(/#1 One/)).toBeInTheDocument();
    expect(readLastSeen()).toBeNull();
  });

  it("does not mark as seen in any view outside a page", async () => {
    for (const view of ["mini", "medium", "full"] as const) {
      await load(showSections(awayCatalog, DETAILS, { view }));
    }
    expect(screen.getAllByText(/#1 One/).length).toBeGreaterThan(0);
    expect(readLastSeen()).toBeNull();
  });

  it("leaves out what is hidden in the settings", async () => {
    setHidden("new:films", true);
    setHidden("hiccups", true);
    await page("away-details", DETAILS);
    expect(screen.queryByRole("heading", { name: "New records" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Hiccups" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Shipped" })).toBeInTheDocument();
  });

  it("says loading, nothing new, or that the hub cannot be reached", async () => {
    body = { since: "a", until: "2026-11-30T07:00:00Z" };
    await page("away-details", DETAILS);
    expect(screen.getByText("Nothing new since you were last here.")).toBeInTheDocument();
  });

  it("says when the hub cannot be reached", async () => {
    await page("away-details", DETAILS, { "/night-shift": () => json({}, 500) });
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach While you were away");
  });

  it("says loading before the answer", async () => {
    await page("away-details", DETAILS, { "/night-shift": () => new Promise<Response>(() => {}) });
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });
});

describe("away detail views", () => {
  it("is short in minis, right for one and many", async () => {
    await load(showSections(awayCatalog, DETAILS, { view: "mini" }));
    expect(screen.getByText("1 change shipped")).toBeInTheDocument();
    expect(screen.getByText("8 new records")).toBeInTheDocument();
    expect(screen.getByText("Films 8")).toBeInTheDocument();
    expect(screen.getByText("1 hiccup")).toBeInTheDocument();
    expect(screen.getByText("gcal is failing")).toBeInTheDocument();
  });

  it("is short in medium with a link to the rest", async () => {
    body.shipped = Array.from({ length: 7 }, (_, i) => ({ kind: "pr", number: i, title: `T${i}`, at: "x", page: "github" }));
    await load(showSections(awayCatalog, ["away-shipped"], { view: "medium" }));
    const box = screen.getByRole("region", { name: "Shipped while away" });
    expect(within(box).getAllByRole("listitem")).toHaveLength(5);
    expect(within(box).getByRole("link", { name: "+2 more" })).toHaveAttribute("href", "#/away/details");
  });

  it("is private and says Nothing right now with Always show", async () => {
    for (const m of awayCatalog) expect(m.private, m.id).toBe(true);
    body = { since: "a", until: "b" };
    await load(showSections(awayCatalog, DETAILS, { always: true }));
    expect(screen.getAllByText("Nothing right now")).toHaveLength(3);
  });
});

describe("the settings", () => {
  it("lists every group, all on by default, under its title", async () => {
    await page("away", ["away-settings"]);
    expect(screen.getByRole("heading", { level: 1, name: "While you were away" })).toBeInTheDocument();
    expect(screen.getByText(/Saved in this browser/)).toBeInTheDocument();
    for (const name of [/Shipped work/, /Hiccups/, /Films/]) expect(screen.getByRole("checkbox", { name })).toBeChecked();
  });

  it("applies a change to every copy, the details and the line at once", async () => {
    // An away session, so the While you were away line shows.
    localStorage.setItem("night-shift-last-active", "2026-01-01T00:00:00Z");
    await load(
      showSections([...awayCatalog, ...upkeepCatalog], ["away-settings", "away-settings", "away-shipped", "night-shift"]),
    );
    expect(screen.getByText(/While you were away: 1 merged/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("checkbox", { name: /Shipped work/ })[0]!);
    for (const box of screen.getAllByRole("checkbox", { name: /Shipped work/ })) expect(box).not.toBeChecked();
    expect(screen.queryByText(/#1 One/)).toBeNull();
    expect(screen.queryByText(/1 merged/)).toBeNull();
    await userEvent.click(screen.getAllByRole("checkbox", { name: /Shipped work/ })[1]!);
    expect(screen.getByText(/#1 One/)).toBeInTheDocument();
  });

  it("counts what is hidden in a mini", async () => {
    await load(showSections(awayCatalog, ["away-settings"], { view: "mini" }));
    expect(screen.getByText("Everything is shown")).toBeInTheDocument();
  });
});
