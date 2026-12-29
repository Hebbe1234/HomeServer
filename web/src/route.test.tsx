import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { parseRoute, sectionHref, topicHref, useEscapeToDay, useRoute } from "./route";

function setHash(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

afterEach(() => {
  window.location.hash = "";
});

describe("parseRoute", () => {
  it("maps hashes to routes", () => {
    expect(parseRoute("")).toEqual({ kind: "day" });
    expect(parseRoute("#/")).toEqual({ kind: "day" });
    expect(parseRoute("#/admin")).toEqual({ kind: "admin" });
    expect(parseRoute("#/admin/arrange")).toEqual({ kind: "arrange" });
    expect(parseRoute("#/admin/arrange/")).toEqual({ kind: "arrange" });
    expect(parseRoute("#/backlog")).toEqual({ kind: "backlog" });
    expect(parseRoute("#/engine")).toEqual({ kind: "engine" });
    expect(parseRoute("#/triage")).toEqual({ kind: "triage" });
    expect(parseRoute("#/access")).toEqual({ kind: "access" });
    expect(parseRoute("#/inbox")).toEqual({ kind: "inbox" });
    expect(parseRoute("#/away")).toEqual({ kind: "away" });
    expect(parseRoute("#/away/details")).toEqual({ kind: "awayDetails" });
    expect(parseRoute("#/edition")).toEqual({ kind: "edition" });
    expect(parseRoute("#/meals")).toEqual({ kind: "meals" });
    expect(parseRoute("#/meals/")).toEqual({ kind: "meals" });
    expect(parseRoute("#/media")).toEqual({ kind: "media" });
    expect(parseRoute("#/media/")).toEqual({ kind: "media" });
    expect(parseRoute("#/media/storage")).toEqual({ kind: "media", view: "storage" });
    // the old Films page lives on Media now
    expect(parseRoute("#/s/letterboxd")).toEqual({ kind: "media" });
    expect(parseRoute("#/s/instapaper")).toEqual({ kind: "source", id: "instapaper" });
    expect(parseRoute("#/s/a%20b")).toEqual({ kind: "source", id: "a b" });
    expect(parseRoute("#/garbage")).toEqual({ kind: "day" });
    expect(parseRoute("#/x/shipped-log")).toEqual({ kind: "section", id: "shipped-log" });
    expect(parseRoute("#/x/a%3Ab/")).toEqual({ kind: "section", id: "a:b" });
    expect(parseRoute("#/x/%E0%A4%A")).toEqual({ kind: "section", id: "%E0%A4%A" });
  });

  it("maps topic hashes, known or not", () => {
    expect(parseRoute("#/t/home")).toEqual({ kind: "topic", id: "home" });
    expect(parseRoute("#/t/me/")).toEqual({ kind: "topic", id: "me" });
    expect(parseRoute("#/t/nope")).toEqual({ kind: "topic", id: "nope" });
    expect(parseRoute(topicHref("outdoors"))).toEqual({ kind: "topic", id: "outdoors" });
    expect(parseRoute("#/t/")).toEqual({ kind: "day" });
  });
});

describe("useRoute", () => {
  it("starts from the current hash and follows hashchange", () => {
    window.location.hash = "#/s/films";
    const { result } = renderHook(() => useRoute());
    expect(result.current).toEqual({ kind: "source", id: "films" });
    setHash("#/");
    expect(result.current).toEqual({ kind: "day" });
    setHash("#/s/nope");
    expect(result.current).toEqual({ kind: "source", id: "nope" });
    setHash("#/t/me");
    expect(result.current).toEqual({ kind: "topic", id: "me" });
    setHash("#/t/upkeep");
    expect(result.current).toEqual({ kind: "topic", id: "upkeep" });
  });
});

describe("useEscapeToDay", () => {
  function Probe({ active }: { active: boolean }) {
    useEscapeToDay(active);
    return <p>probe</p>;
  }
  it("goes back to the Day screen on Escape when active", () => {
    window.location.hash = "#/s/films";
    render(<Probe active />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(window.location.hash).toBe("#/");
    expect(screen.getByText("probe")).toBeInTheDocument();
  });
  it("does nothing when inactive", () => {
    window.location.hash = "#/s/films";
    render(<Probe active={false} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(window.location.hash).toBe("#/s/films");
  });
});

describe("section route", () => {
  it("follows from one section to another", () => {
    const { result } = renderHook(() => useRoute());
    setHash(sectionHref("a"));
    expect(result.current).toEqual({ kind: "section", id: "a" });
    const first = result.current;
    setHash("#/x/a/");
    expect(result.current).toBe(first);
    setHash(sectionHref("b:c"));
    expect(result.current).toEqual({ kind: "section", id: "b:c" });
  });
});
