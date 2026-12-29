import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Fold } from "../components/Fold";
import { resetCardEvents } from "../hooks/useCardEvents";
import { resetGuestMemory } from "../hooks/useGuest";
import { LayoutPage, SingleSection } from "./LayoutPage";
import { calls, docOf, fake, fakeHub, hubDoc, json, place, renderWith, settle, today } from "./testHub";
import { useTodayData } from "./PageData";

afterEach(() => {
  cleanup();
  resetCardEvents();
  localStorage.clear();
  vi.unstubAllGlobals();
});

const useDated = () => ({ data: useTodayData().data?.date ?? null, relevant: true });

describe("LayoutPage", () => {
  it("shows title, back link and the page's sections, asking for today only if needed", async () => {
    const hub = fakeHub();
    await renderWith([fake("a")], <LayoutPage id="home" />);
    expect(screen.getByRole("heading", { name: "Today & home" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Today$/ })).toHaveAttribute("href", "#/");
    expect(screen.getByText("a full")).toBeInTheDocument();
    expect(calls(hub, "/today")).toBe(0);
    cleanup();
    await renderWith([fake("b", { today: true }, { use: useDated })], <LayoutPage id="home" />);
    expect(screen.getByText(`${today().date} full`)).toBeInTheDocument();
    expect(calls(hub, "/today")).toBe(1);
  });

  it("folds rarely used sections behind More", async () => {
    fakeHub({
      "/ui-engagement": () =>
        json({ window_days: 30, min_views: 5, grace_days: 14, cards: [], dead: [], retired: [], collapse_enabled: true, note_budget: 1 }),
    });
    await renderWith([fake("a", { folds: true }), fake("b", { folds: true })], <LayoutPage id="home" />);
    expect(screen.getByText("a full")).toBeInTheDocument();
    expect(screen.queryByText("b full")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More (1)" }));
    await settle();
    expect(screen.getByText("b full")).toBeInTheDocument();
  });

  it("shows a page the owner made", async () => {
    const doc = docOf({ "c-mine": [place("a", { placed: true })] }, ["a"]);
    doc.pages.push({ id: "c-mine", label: "Mine", button: true, custom: true });
    fakeHub({ "/ui/layout": hubDoc(doc) });
    await renderWith([fake("a")], <LayoutPage id="c-mine" />);
    expect(screen.getByRole("heading", { name: "Mine" })).toBeInTheDocument();
    expect(screen.getByText("a full")).toBeInTheDocument();
  });

  it("waits for the hub before saying a page is not there", async () => {
    fakeHub({ "/ui/layout": () => new Promise<Response>(() => {}) });
    await renderWith([fake("a")], <LayoutPage id="c-new" />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    cleanup();
    fakeHub();
    await renderWith([fake("a")], <LayoutPage id="constructor" />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });
});

describe("a page a guest would find empty", () => {
  const mine = () => {
    const doc = docOf({ "c-mine": [place("a", { placed: true })] }, ["a"]);
    doc.pages.push({ id: "c-mine", label: "Gift ideas", button: true, custom: true });
    return hubDoc(doc);
  };
  const secret = [fake("a", { private: true, area: null })];

  const WORDS = "Nothing to show while guest mode is on. You can turn it off on the home page.";

  it("says why it is empty while guest mode is on, without its title", async () => {
    fakeHub({ "/ui/layout": mine(), "/guest-mode": () => json({ active: true, reason: null, until: null }) });
    await renderWith(secret, <LayoutPage id="c-mine" />);
    expect(screen.getByText(WORDS)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Today$/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading")).toBeNull();
    expect(screen.queryByText("Gift ideas")).toBeNull();
  });

  it("says Loading while guest mode is unknown", async () => {
    fakeHub({ "/ui/layout": mine(), "/guest-mode": () => new Promise<Response>(() => {}) });
    await renderWith(secret, <LayoutPage id="c-mine" />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("Gift ideas")).toBeNull();
  });

  it("is the page itself for the owner", async () => {
    fakeHub({ "/ui/layout": mine(), "/guest-mode": () => json({ active: false, reason: null, until: null }) });
    await renderWith(secret, <LayoutPage id="c-mine" />);
    expect(screen.getByRole("heading", { name: "Gift ideas" })).toBeInTheDocument();
    expect(screen.getByText("a full")).toBeInTheDocument();
  });

  it("is still there for a guest when one section on it is public", async () => {
    const doc = docOf({ "c-mine": [place("a"), place("b")] }, ["a", "b"]);
    doc.pages.push({ id: "c-mine", label: "Garden", button: true, custom: true });
    fakeHub({ "/ui/layout": hubDoc(doc), "/guest-mode": () => json({ active: true, reason: null, until: null }) });
    await renderWith([...secret, fake("b")], <LayoutPage id="c-mine" />);
    expect(screen.getByRole("heading", { name: "Garden" })).toBeInTheDocument();
    expect(screen.getByText("b full")).toBeInTheDocument();
  });
});

describe("SingleSection", () => {
  it("shows the full view, always on, even for a section in no area", async () => {
    fakeHub();
    await renderWith([fake("a", { area: null })], <SingleSection id="a" />);
    expect(screen.getByText("a full")).toBeInTheDocument();
    cleanup();
    await renderWith([fake("b", { area: null, state: { relevant: false } })], <SingleSection id="b" />);
    expect(screen.getByText("Nothing right now")).toBeInTheDocument();
  });

  it("an unknown section id shows not found on #/x", async () => {
    fakeHub();
    await renderWith([fake("a")], <SingleSection id="nope" />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });

  it("says nothing about a private section to a guest", async () => {
    fakeHub({ "/guest-mode": () => json({ active: true, reason: "manual", until: null }) });
    const catalog = [fake("a", { private: true })];
    const { container } = await renderWith(catalog, <SingleSection id="a" />);
    expect(screen.getByText("Nothing to show while guest mode is on. You can turn it off on the home page.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Today$/ })).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/Label a|a full/);
    expect(catalog[0]?.load).not.toHaveBeenCalled();
    cleanup();
    resetGuestMemory(); // else the answer above is still known
    fakeHub({ "/guest-mode": () => new Promise<Response>(() => {}) });
    await renderWith(catalog, <SingleSection id="a" />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    cleanup();
    fakeHub({ "/guest-mode": () => json({ active: true, reason: "manual", until: null }) });
    await renderWith([fake("b")], <SingleSection id="b" />);
    expect(screen.getByText("b full")).toBeInTheDocument();
  });
});

describe("folds", () => {
  const folded = () => fake("a", {}, { Full: () => <Fold title="Panel">inside</Fold> });

  it("start open on #/x/<id>, where the section is the page", async () => {
    fakeHub();
    await renderWith([folded()], <SingleSection id="a" />);
    expect(screen.getByRole("group")).toHaveAttribute("open");
  });

  it("stay closed on a normal page", async () => {
    fakeHub();
    await renderWith([folded()], <LayoutPage id="home" />);
    expect(screen.getByRole("group")).not.toHaveAttribute("open");
  });
});
