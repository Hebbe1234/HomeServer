import { act, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { showSections } from "../showSections";
import { calls, docOf, fakeHub, hubDoc, json, place, renderWith, settle } from "../testHub";
import { Area } from "../Area";
import { PageData } from "../PageData";
import { engineCatalog } from "./catalog";
import { EngineRoom } from "./EngineRoom";
import { merge } from "./useEngine";

const ev = (id: string, label: string, ok = true) => ({ id, at: "2026-12-29T10:00:00Z", kind: "source_run", label, detail: "run: 3 records", ok });
let events: ReturnType<typeof ev>[];
let lamps: unknown;
let hub: ReturnType<typeof fakeHub>;
const IDS = ["engine-feed", "engine-lamps", "engine-vitals"];

function reducedMotion(on: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("reduce"), media: q, addEventListener() {}, removeEventListener() {} }));
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

async function page() {
  const doc = docOf({ engine: IDS.map((id) => place(id)) });
  doc.pages.push({ id: "engine", label: "Engine room", button: false, custom: false });
  hub = fakeHub({
    "/ui/layout": hubDoc(doc),
    "/engine/events": () => json({ events }),
    "/engine/lamps": () => json(lamps),
  });
  const result = await renderWith(engineCatalog, <EngineRoom />);
  for (let i = 0; i < 4; i++) await settle();
  return result;
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 11, 29, 14, 0, 0));
  events = [ev("2", "weather"), ev("1", "todoist")];
  lamps = {
    sources: [
      { name: "weather", state: "up", last_ok_at: "2026-12-29T09:55:00Z" },
      { name: "fuel", state: "failing", last_ok_at: null },
    ],
    vitals: { disk_free_gb: 120.5, mem_used_pct: 41, load1: 0.5 },
    next_run: { source: "weather", at: "2026-12-29T14:05:00Z" },
  };
  reducedMotion(false);
  hub = fakeHub({ "/engine/events": () => json({ events }), "/engine/lamps": () => json(lamps) });
});
afterEach(() => {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the engine room page", () => {
  it("draws title, grid, feed, lamps, vitals and the next run", async () => {
    const { container } = await page();
    expect(screen.getByRole("heading", { name: "Engine room" })).toBeInTheDocument();
    expect(container.querySelector(".engine-page")).not.toHaveClass("engine-night");
    const grid = container.querySelector(".engine-grid") as HTMLElement;
    expect(grid.querySelector('[data-slot="engine-feed"] .engine-feed')).not.toBeNull();
    expect(screen.getByRole("list", { name: "What the hub did lately" })).toHaveTextContent("run: 3 records");
    expect(screen.getByTestId("lamp-weather")).toHaveClass("engine-lamp-up");
    expect(screen.getByTestId("lamp-fuel")).toHaveAttribute("title", "never ok");
    expect(screen.getByText("120.5 GB free · memory 41% · load 0.5")).toBeInTheDocument();
    expect(screen.getByText(/Next run: weather at/)).toBeInTheDocument();
  });

  it("shares one request between lamps and vitals", async () => {
    await page();
    expect(calls(hub, "/engine/lamps")).toBe(1);
  });

  it("polls every 5 s on its own page, keeps 100 and fades in only new rows", async () => {
    await page();
    expect(document.querySelector(".engine-row-new")).toBeNull();
    events = [ev("3", "Fresh"), ...events];
    await advance(5_100);
    expect(screen.getByText("Fresh").closest(".engine-row")).toHaveClass("engine-row-new");
    expect(screen.getByText("weather", { selector: ".engine-label" }).closest(".engine-row")).not.toHaveClass("engine-row-new");
    events = Array.from({ length: 120 }, (_, i) => ev(`n${i}`, `Row ${i}`));
    await advance(5_100);
    expect(document.querySelectorAll(".engine-row")).toHaveLength(100);
  });

  it("does not animate with reduced motion", async () => {
    reducedMotion(true);
    await page();
    events = [ev("3", "Fresh"), ...events];
    await advance(5_100);
    expect(screen.getByText("Fresh").closest(".engine-row")).not.toHaveClass("engine-row-new");
  });

  it("dims and polls every 15 s after midnight", async () => {
    vi.setSystemTime(new Date(2026, 11, 30, 0, 30, 0));
    const { container } = await page();
    expect(container.querySelector(".engine-page")).toHaveClass("engine-night");
    const before = calls(hub, "/engine/events");
    await advance(10_000);
    expect(calls(hub, "/engine/events")).toBe(before);
    await advance(5_500);
    expect(calls(hub, "/engine/events")).toBe(before + 1);
  });

  it("pauses while the tab is hidden", async () => {
    await page();
    let hidden = true;
    Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
    const before = calls(hub, "/engine/events");
    await advance(20_000);
    expect(calls(hub, "/engine/events")).toBe(before);
    hidden = false;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await advance(50);
    expect(calls(hub, "/engine/events")).toBe(before + 1);
  });

  it("says when the hub cannot be reached", async () => {
    const doc = docOf({ engine: IDS.map((id) => place(id)) });
    doc.pages.push({ id: "engine", label: "Engine room", button: false, custom: false });
    fakeHub({ "/ui/layout": hubDoc(doc), "/engine/events": () => json({}, 500), "/engine/lamps": () => json({}, 500) });
    await renderWith(engineCatalog, <EngineRoom />);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Engine room");
  });
});

function fakeHubOnHome() {
  hub = fakeHub({
    "/ui/layout": hubDoc(docOf({ home: IDS.map((id) => place(id)) })),
    "/engine/events": () => json({ events }),
    "/engine/lamps": () => json(lamps),
  });
}

describe("engine sections away from their page", () => {
  it("remembers only the last few hundred events", () => {
    const batch = (from: number) => Array.from({ length: 40 }, (_, i) => ev(`e${from - i}`, "x"));
    let feed = merge(null, batch(39));
    for (let n = 1; n < 30; n++) feed = merge(feed, batch(39 + n * 40));
    expect(feed.seen.size).toBe(300);
    expect(feed.seen.has(`e${39 + 29 * 40}`)).toBe(true);
    expect(feed.seen.has("e0")).toBe(false);
  });

  it("does not call idle sources fine", async () => {
    const lamp = (name: string, state: string) => ({ name, state, last_ok_at: null });
    lamps = { sources: [...Array.from({ length: 10 }, (_, i) => lamp(`s${i}`, "up")), lamp("a", "idle"), lamp("b", "idle")], vitals: null, next_run: null };
    await showSections(engineCatalog, ["engine-lamps"], { view: "mini" });
    expect(screen.getByText("12 sources, 2 never tried")).toBeInTheDocument();
    expect(screen.queryByText(/all fine/)).toBeNull();
  });

  it("polls once a minute away from its own page", async () => {
    fakeHubOnHome();
    await renderWith(
      engineCatalog,
      <PageData needsToday={false}>
        <Area area="home" />
      </PageData>,
    );
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByRole("list", { name: "What the hub did lately" })).toBeInTheDocument();
    const feed = calls(hub, "/engine/events");
    const lampCalls = calls(hub, "/engine/lamps");
    await advance(55_000);
    expect(calls(hub, "/engine/events")).toBe(feed);
    expect(calls(hub, "/engine/lamps")).toBe(lampCalls);
    await advance(6_000);
    expect(calls(hub, "/engine/events")).toBe(feed + 1);
  });

  it("says the most important in a mini", async () => {
    events = [ev("3", "fuel", false), ...events];
    await showSections(engineCatalog, IDS, { view: "mini" });
    const feed = screen.getByRole("region", { name: "Engine feed" });
    expect(feed.querySelectorAll(".mini-line")).toHaveLength(2);
    expect(feed).toHaveTextContent("fuel: run: 3 records");
    expect(screen.getByRole("region", { name: "Source lamps" })).toHaveTextContent("1 source failing");
    expect(screen.getByRole("region", { name: "Source lamps" })).toHaveTextContent("fuel");
    const box = screen.getByRole("region", { name: "Box vitals" });
    expect(box).toHaveTextContent("120.5 GB free");
    expect(box.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
  });

  it("counts many failing lamps and says when all are up", async () => {
    lamps = { sources: [{ name: "a", state: "up", last_ok_at: null }], vitals: null, next_run: null };
    await showSections(engineCatalog, ["engine-lamps"], { view: "mini" });
    expect(screen.getByText("1 source, all fine")).toBeInTheDocument();
  });

  it("is short in medium, with a link when it leaves rows out", async () => {
    events = Array.from({ length: 30 }, (_, i) => ev(`n${i}`, `Row ${i}`));
    await showSections(engineCatalog, IDS, { view: "medium" });
    const feed = screen.getByRole("region", { name: "Engine room" });
    expect(within(feed).getAllByRole("listitem")).toHaveLength(8);
    expect(within(feed).getByRole("link", { name: "All in the engine room" })).toHaveAttribute("href", "#/engine");
  });

  it("draws nothing without data, a word with Always show, and two copies agree", async () => {
    events = [];
    lamps = { sources: [], vitals: null, next_run: null };
    const { container, unmount } = await showSections(engineCatalog, IDS);
    expect(container.querySelector(".slot")).toBeNull();
    unmount();
    events = [ev("9", "Later")];
    await showSections(engineCatalog, ["engine-feed", "engine-feed"]);
    expect(screen.getAllByText("Later")).toHaveLength(2);
  });
});
