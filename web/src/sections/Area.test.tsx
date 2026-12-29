import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { resetCardEvents } from "../hooks/useCardEvents";
import { LayoutProvider } from "../hooks/useLayout";
import { Area } from "./Area";
import { PageData, useSectionGuest, useTodayData } from "./PageData";
import { calls, docOf, fake, fakeHub, hubDoc, json, place, renderWith, settle, today } from "./testHub";

afterEach(() => {
  cleanup();
  resetCardEvents();
  localStorage.clear();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const page = (area: string, foldable = false, needsToday = false) => (
  <PageData needsToday={needsToday}>
    <Area area={area} foldable={foldable} />
  </PageData>
);

describe("Area", () => {
  it("picks the view from the area", async () => {
    const catalog = [fake("a", { area: "front:side" }), fake("b", { area: "front:main" }), fake("c")];
    fakeHub();
    const { container } = await renderWith(
      catalog,
      <PageData needsToday={false}>
        <Area area="front:side" />
        <Area area="front:main" />
        <Area area="home" />
      </PageData>,
    );
    expect(screen.getByText("a mini")).toBeInTheDocument();
    expect(screen.getByText("b medium")).toBeInTheDocument();
    expect(screen.getByText("c full")).toBeInTheDocument();
    expect(container.querySelector('.slot[data-slot="a"]')).not.toBeNull();
    expect(screen.getByRole("link", { name: "Open Label a" })).toHaveAttribute("href", "#/x/a");
    expect(screen.queryByRole("link", { name: "Open Label b" })).toBeNull();
  });

  it("gives a mini no Open link when its view has its own link or button, even a late one", async () => {
    let add = () => {};
    function Late() {
      const [on, setOn] = useState(false);
      add = () => setOn(true);
      return on ? <button type="button">Do it</button> : <p>waiting</p>;
    }
    const catalog = [
      fake("a", { area: "front:side" }, { Mini: () => <a href="#/s/x">there</a> }),
      fake("b", { area: "front:side" }, { Mini: Late }),
    ];
    fakeHub();
    await renderWith(catalog, page("front:side"));
    expect(screen.queryByRole("link", { name: "Open Label a" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open Label b" })).toBeInTheDocument();
    await act(async () => add());
    expect(screen.queryByRole("link", { name: "Open Label b" })).toBeNull();
  });

  it("renders nothing for a section with no data or nothing relevant", async () => {
    const catalog = [fake("a", { state: { data: null } }), fake("b", { state: { relevant: false } })];
    fakeHub();
    const { container } = await renderWith(catalog, page("home"));
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("always shows Nothing right now", async () => {
    const catalog = [fake("a", { state: { data: null } }), fake("b", { state: { relevant: false } })];
    fakeHub({ "/ui/layout": hubDoc(docOf({ home: [place("a", { always: true }), place("b", { always: true })] }, ["a", "b"])) });
    await renderWith(catalog, page("home"));
    expect(screen.getByText("Label a")).toBeInTheDocument();
    expect(screen.getByText("No data yet")).toBeInTheDocument();
    expect(screen.getByText("Label b")).toBeInTheDocument();
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("hides private sections until guest status is known", async () => {
    const use = vi.fn(() => ({ data: "secret", relevant: true }));
    const catalog = [fake("a", { private: true }, { use }), fake("b")];
    let answer: (r: Response) => void = () => {};
    fakeHub({ "/guest-mode": () => new Promise<Response>((resolve) => (answer = resolve)) });
    await renderWith(catalog, page("home"));
    expect(screen.getByText("b full")).toBeInTheDocument();
    expect(screen.queryByText(/secret/)).toBeNull();
    expect(catalog[0]?.load).not.toHaveBeenCalled();
    expect(use).not.toHaveBeenCalled();
    await act(async () => answer(json({ active: false, reason: null, until: null })));
    await settle();
    expect(screen.getByText("secret full")).toBeInTheDocument();
  });

  it("keeps private sections hidden while guest mode is on or the request fails", async () => {
    const catalog = [fake("a", { private: true })];
    for (const answer of [() => json({ active: true, reason: "manual", until: null }), () => json({}, 500)]) {
      fakeHub({ "/guest-mode": answer });
      const { unmount } = await renderWith(catalog, page("home"));
      expect(screen.queryByText("a full")).toBeNull();
      expect(catalog[0]?.load).not.toHaveBeenCalled();
      unmount();
    }
  });

  it("follows a guest toggle at once and refetches today", async () => {
    let flip: (on: boolean) => Promise<void> = async () => {};
    const catalog = [
      fake("a", { private: true }),
      fake("t", { today: true }, {
        use: () => {
          flip = useSectionGuest().toggle;
          return { data: useTodayData().data?.date ?? null, relevant: true };
        },
      }),
    ];
    const hub = fakeHub({ "POST /guest-mode": () => json({ active: true, reason: "manual", until: null }) });
    await renderWith(catalog, page("home", false, true));
    expect(screen.getByText("a full")).toBeInTheDocument();
    const before = calls(hub, "/today");
    await act(async () => flip(true));
    await settle();
    expect(screen.queryByText("a full")).toBeNull();
    expect(calls(hub, "/today")).toBe(before + 1);
  });

  it("a crashing section leaves its neighbours", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const boom = () => {
      throw new Error("boom");
    };
    const broken = fake("b");
    broken.load = vi.fn(async () => Promise.reject(new Error("chunk gone")));
    const catalog = [fake("a", {}, { Full: boom }), broken, fake("c")];
    fakeHub();
    await renderWith(catalog, page("home"));
    expect(screen.getByText("c full")).toBeInTheDocument();
    expect(screen.getByText("Could not show Label a.")).toBeInTheDocument();
    expect(screen.getByText("Could not show Label b.")).toBeInTheDocument();
  });

  it("a section in no area loads nothing", async () => {
    const catalog = [fake("a"), fake("b", { area: null })];
    fakeHub();
    await renderWith(catalog, page("home"));
    expect(catalog[0]?.load).toHaveBeenCalledTimes(1);
    expect(catalog[1]?.load).not.toHaveBeenCalled();
  });

  it("loads a module once across mounts", async () => {
    const catalog = [fake("a")];
    fakeHub();
    (await renderWith(catalog, page("home"))).unmount();
    await renderWith(catalog, page("home"));
    expect(screen.getByText("a full")).toBeInTheDocument();
    expect(catalog[0]?.load).toHaveBeenCalledTimes(1);
  });

  it("asks for today once for three sections", async () => {
    const use = () => ({ data: useTodayData().data?.date ?? null, relevant: true });
    const catalog = ["a", "b", "c"].map((id) => fake(id, { today: true }, { use }));
    const hub = fakeHub();
    await renderWith(catalog, page("home", false, true));
    expect(screen.getAllByText(`${today().date} full`)).toHaveLength(3);
    expect(calls(hub, "/today")).toBe(1);
  });

  it("asks for no today when no section needs it", async () => {
    const use = () => ({ data: String(useTodayData().data), relevant: true });
    const hub = fakeHub();
    await renderWith([fake("a", {}, { use })], page("home"));
    expect(screen.getByText("null full")).toBeInTheDocument();
    expect(calls(hub, "/today")).toBe(0);
  });

  const engagement = (hidden: number) => ({
    window_days: 30,
    min_views: 5,
    grace_days: 14,
    cards: [],
    dead: [],
    retired: [],
    collapse_enabled: true,
    note_budget: hidden,
  });

  it("never folds a section placed by hand", async () => {
    const catalog = ["a", "b", "c", "d"].map((id) => fake(id, { folds: true }));
    fakeHub({
      "/ui-engagement": () => json(engagement(1)),
      "/ui/layout": hubDoc(docOf({ home: [place("a"), place("b"), place("c", { placed: true }), place("d")] }, ["a", "b", "c", "d"])),
    });
    await renderWith(catalog, page("home", true));
    expect(screen.getByText("a full")).toBeInTheDocument();
    expect(screen.getByText("c full")).toBeInTheDocument();
    expect(screen.queryByText("b full")).toBeNull();
    expect(screen.queryByText("d full")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More (2)" }));
    await settle();
    expect(screen.getByText("b full")).toBeInTheDocument();
    expect(screen.getByText("d full")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Fewer" }));
    expect(screen.queryByText("b full")).toBeNull();
  });

  it("gives the budget only to sections with something to show, and keeps urgent ones", async () => {
    const catalog = [
      fake("a", { folds: true, state: { relevant: false } }),
      fake("b", { folds: true }),
      fake("c", { folds: true, state: { urgent: true } }),
    ];
    fakeHub({ "/ui-engagement": () => json(engagement(1)) });
    await renderWith(catalog, page("home", true));
    expect(screen.getByText("b full")).toBeInTheDocument();
    expect(screen.getByText("c full")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /More/ })).toBeNull();
  });

  it("asks for engagement only in a foldable area with something to fold", async () => {
    const hub = fakeHub();
    await renderWith([fake("a", { folds: true })], page("home"));
    cleanup();
    await renderWith([fake("a")], page("home", true));
    expect(calls(hub, "/ui-engagement")).toBe(0);
  });

  it("waits with sections after the eighth until they are near", async () => {
    const seen: { el: Element; show: () => void; margin: string | undefined }[] = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(
          private cb: (entries: { isIntersecting: boolean }[]) => void,
          private options?: { rootMargin?: string },
        ) {}
        observe(el: Element) {
          if (el.className !== "section-placeholder") return; // card tracking observes too
          seen.push({ el, margin: this.options?.rootMargin, show: () => this.cb([{ isIntersecting: true }]) });
        }
        disconnect() {}
      },
    );
    const catalog = ["a", "b", "c", "d", "e", "f", "g", "h", "i"].map((id) => fake(id));
    fakeHub();
    const { container } = await renderWith(catalog, page("home"));
    expect(screen.getByText("h full")).toBeInTheDocument();
    expect(screen.queryByText("i full")).toBeNull();
    expect(catalog[8]?.load).not.toHaveBeenCalled();
    expect(container.querySelectorAll(".section-placeholder")).toHaveLength(1);
    expect(seen[0]?.margin).toBe("800px");
    await act(async () => seen[0]?.show());
    await settle();
    expect(screen.getByText("i full")).toBeInTheDocument();
    expect(container.querySelector(".section-placeholder")).toBeNull();
  });

  it("loads every section of a foldable area at once", async () => {
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
    const catalog = ["a", "b", "c", "d", "e", "f", "g"].map((id) => fake(id, { folds: true }));
    fakeHub();
    const { container } = await renderWith(catalog, page("home", true));
    expect(screen.getByText("g full")).toBeInTheDocument();
    expect(container.querySelector(".section-placeholder")).toBeNull();
  });

  /** Fake timers: renders, and lets `ms` pass with the loads and retries in it. */
  const pass = (ms = 1000) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

  it("lets a failed section try again after five minutes, and not before", async () => {
    vi.useFakeTimers();
    vi.spyOn(console, "error").mockImplementation(() => {});
    let broken = true;
    const Full = vi.fn(() => {
      if (broken) throw new Error("boom");
      return <p>a is back</p>;
    });
    const catalog = [fake("a", {}, { Full })];
    fakeHub();
    render(<LayoutProvider catalog={catalog}>{page("home")}</LayoutProvider>);
    await pass();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not show Label a.");
    const tries = Full.mock.calls.length;
    await pass(4 * 60_000);
    expect(Full.mock.calls.length).toBe(tries);
    await pass(60_000);
    expect(Full.mock.calls.length).toBeGreaterThan(tries);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    broken = false;
    await pass(5 * 60_000);
    expect(screen.getByText("a is back")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("tries a failed load again when the page becomes visible", async () => {
    vi.useFakeTimers();
    vi.spyOn(console, "error").mockImplementation(() => {});
    const meta = fake("a");
    const load = meta.load;
    meta.load = vi.fn().mockRejectedValueOnce(new Error("offline")).mockImplementation(load);
    fakeHub();
    render(<LayoutProvider catalog={[meta]}>{page("home")}</LayoutProvider>);
    await pass();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(meta.load).toHaveBeenCalledTimes(1);
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    await pass();
    expect(screen.getByText("a full")).toBeInTheDocument();
    expect(meta.load).toHaveBeenCalledTimes(2);
  });

  it("skips sections this build does not know, and survives an odd area name", async () => {
    fakeHub({ "/ui/layout": hubDoc(docOf({ home: [place("gone"), place("a"), place("a")] }, ["a"])) });
    await renderWith(
      [fake("a")],
      <PageData needsToday={false}>
        <Area area="home" />
        <Area area="constructor" />
      </PageData>,
    );
    expect(screen.getAllByText("a full")).toHaveLength(1);
  });
});
