import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { json, fakeHub, renderWith, settle } from "../testHub";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { homeCatalog } from "./catalog";
import { lines, openLink, show, showPair } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "shipped")!;
const NOW = new Date(2026, 11, 27, 12, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  resetAnswered();
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// As shipped.py writes them: one sentence per area, "Area: latest change (+N more)".
const item = (sentence: string) => ({ area: sentence.split(":")[0], sentence, link: null, plain: null });
const log = (extra = {}) => ({
  week: "2026-W52",
  items: [item("Web: Topic pages arrived"), item("Fuel: The card now shows petrol prices for the whole week ahead (+12 more)"), item("Third thing")],
  generated_at: "2026-12-27T06:00:00Z",
  dismissed: false,
  ...extra,
});
const hub = (body: unknown = log()) => ({
  "/shipped": () => json(body),
  "POST /shipped/dismiss": () => json({}),
});
const SUNDAY = new Date(2026, 11, 27, 12, 0, 0);
const gotIt = () => screen.queryByRole("button", { name: "Got it" });
const slot = () => document.querySelector('[data-slot="shipped"]');

describe("shipped section", () => {
  it("mini counts the areas and cuts long sentences but not their count", async () => {
    await show(meta, "mini", hub());
    expect(screen.getByRole("heading", { name: "New this week" })).toBeInTheDocument();
    expect(lines()).toEqual(["3 areas updated", "Web: Topic pages arrived", "Fuel: The card now shows petrol… (+12 more)"]);
    expect(openLink()).not.toBeNull();
  });

  it("mini counts one area", async () => {
    await show(meta, "mini", hub(log({ items: [item("Web: Topic pages arrived")] })));
    expect(lines()[0]).toBe("1 area updated");
  });

  it.each(["medium", "full"] as const)("%s has the card, Got it and All weeks", async (view) => {
    await show(meta, view, hub());
    expect(screen.getByText("Third thing")).toBeInTheDocument();
    expect(gotIt()).not.toBeNull();
    expect(screen.getByRole("link", { name: "All weeks" })).toHaveAttribute("href", "#/shipped");
    expect(meta.folds).toBe(true);
  });

  it("medium shows five of a long week and links to the rest", async () => {
    await show(meta, "medium", hub(log({ items: [1, 2, 3, 4, 5, 6, 7].map((n) => item(`Thing ${n}`)) })));
    expect(screen.getByText("Thing 5")).toBeInTheDocument();
    expect(screen.queryByText("Thing 6")).toBeNull();
    expect(screen.getByRole("link", { name: "+2 more" })).toHaveAttribute("href", "#/x/shipped");
  });

  it("Got it removes it altogether", async () => {
    await show(meta, "full", hub());
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    await settle();
    expect(slot()).toBeNull();
  });

  it.each([
    ["on a Tuesday", new Date(2026, 11, 29, 12, 0, 0), log()],
    ["after Got it", SUNDAY, log({ dismissed: true })],
    ["without items", SUNDAY, log({ items: [] })],
  ])("is not relevant %s", async (_name, when, body) => {
    vi.setSystemTime(when);
    await show(meta, "full", hub(body));
    expect(slot()).toBeNull();
  });

  describe.each([
    ["on a Tuesday", new Date(2026, 11, 29, 12, 0, 0), log()],
    ["after Got it", SUNDAY, log({ dismissed: true })],
  ])("with Always show %s", (_name, when, body) => {
    beforeEach(() => vi.setSystemTime(when));

    it.each(["medium", "full"] as const)("%s shows the latest week without Got it", async (view) => {
      await show(meta, view, hub(body), true);
      expect(screen.getByText("Web: Topic pages arrived")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "All weeks" })).toBeInTheDocument();
      expect(gotIt()).toBeNull();
      expect(screen.queryByText("Nothing right now")).toBeNull();
    });

    it("mini shows it too", async () => {
      await show(meta, "mini", hub(body), true);
      expect(lines()[0]).toBe("3 areas updated");
    });
  });

  it("keeps the week in view when Got it is tapped with Always show", async () => {
    await show(meta, "full", hub(), true);
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    await settle();
    expect(screen.getByText("Third thing")).toBeInTheDocument();
    expect(gotIt()).toBeNull();
  });

  it("Got it in one copy clears the other at once", async () => {
    await showPair(meta, hub());
    expect(document.querySelectorAll('[data-slot="shipped"]')).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "Got it" })[0]!);
    await settle();
    expect(slot()).toBeNull();
  });

  it("with Always show both copies keep the week and lose Got it", async () => {
    await showPair(meta, hub(), true);
    fireEvent.click(screen.getAllByRole("button", { name: "Got it" })[0]!);
    await settle();
    expect(screen.getAllByText("Third thing")).toHaveLength(2);
    expect(gotIt()).toBeNull();
  });

  it("shows the next week's log after Got it, without a reload", async () => {
    let body = log();
    await showPair(meta, { ...hub(), "/shipped": () => json(body) });
    fireEvent.click(screen.getAllByRole("button", { name: "Got it" })[0]!);
    await settle();
    expect(slot()).toBeNull();
    body = log({ week: "2026-W53", items: [item("Next week's thing")] });
    fireEvent(document, new Event("visibilitychange"));
    await settle();
    expect(screen.getAllByText("Next week's thing")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Got it" })).toHaveLength(2);
  });

  it("still says nothing when there is no week to show", async () => {
    await show(meta, "full", hub(log({ items: [] })), true);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("does not count as present when shown only because of Always show", async () => {
    vi.setSystemTime(new Date(2026, 11, 29, 12, 0, 0));
    const onState = vi.fn();
    fakeHub(hub());
    await renderWith(
      [meta],
      <PageData needsToday={false}>
        <SectionHost meta={meta} view="full" always onState={onState} />
      </PageData>,
    );
    expect(screen.getByText("Third thing")).toBeInTheDocument();
    expect(onState).toHaveBeenCalled();
    expect(onState.mock.calls.every(([, present]) => present === false)).toBe(true);
  });
});
