import { describe, expect, it } from "vitest";

import { topicHref } from "../route";
import {
  addCopy,
  addPage,
  defaultLayout,
  deletePage,
  mergeLayout,
  movePage,
  moveSection,
  notShown,
  resetPage,
  setAlways,
  updatePage,
  viewFor,
  type AreaId,
  type LayoutDoc,
} from "./layout";
import { BUILTIN_PAGES, pageHref } from "./pages";
import type { SectionMeta } from "./types";

function meta(id: string, area: AreaId | null): SectionMeta {
  return { id, area, label: id, description: id, private: false, load: () => Promise.reject(new Error("unused")) };
}

const catalog = [
  meta("weather", "front:side"),
  meta("prices", "front:side"),
  meta("brief", "front:main"),
  meta("timeline", "front:main"),
  meta("counts", "github"),
  meta("boxpet", null),
];
const allIds = catalog.map((m) => m.id);

const ids = (doc: LayoutDoc, area: AreaId) => (doc.areas[area] ?? []).map((p) => p.section);

/** Freeze all the way down, so that any mutation of an input throws. */
function frozen<T>(value: T): T {
  if (typeof value === "object" && value !== null) {
    Object.values(value).forEach(frozen);
    Object.freeze(value);
  }
  return value;
}

const base = () => frozen(defaultLayout(catalog));

describe("viewFor", () => {
  it("picks the view from the place", () => {
    expect(viewFor("front:side")).toBe("mini");
    expect(viewFor("front:main")).toBe("medium");
    expect(viewFor("github")).toBe("full");
  });
});

describe("pages", () => {
  it("has the movable pages first, with buttons as on today's site", () => {
    expect(BUILTIN_PAGES.slice(0, 6).map((p) => [p.id, p.label, p.button, p.movable])).toEqual([
      ["home", "Today & home", true, true],
      ["outdoors", "Outdoors", true, true],
      ["me", "Me", true, true],
      ["upkeep", "Housekeeping", true, true],
      ["media", "Media", true, true],
      ["github", "Dev", false, true],
    ]);
    expect(BUILTIN_PAGES.slice(6).some((p) => p.button)).toBe(false);
    // The pages converted since, in page order.
    expect(BUILTIN_PAGES.slice(6).filter((p) => p.movable).map((p) => p.id)).toEqual(["media-storage", "admin", "backlog", "access", "triage", "inbox", "away", "away-details", "edition", "meals", "shipped", "engine", "parcels", "instapaper", "ynab", "network", "weather", "whats_on", "goals", "trips", "notes", "gaps", "standing-orders", "library", "storygraph", "person"]);
  });

  it("has unique ids the hub accepts, and short labels", () => {
    const pageIds = BUILTIN_PAGES.map((p) => p.id);
    expect(new Set(pageIds).size).toBe(pageIds.length);
    for (const page of BUILTIN_PAGES) {
      expect(page.id).toMatch(/^[a-z0-9][a-z0-9:_-]{0,59}$/);
      expect(page.label.length).toBeGreaterThan(0);
      expect(page.label.length).toBeLessThanOrEqual(40);
    }
  });

  it("gives built-in pages their address and custom pages a topic address", () => {
    expect(pageHref("github")).toBe("#/s/github");
    expect(pageHref("media")).toBe("#/media");
    expect(pageHref("home")).toBe("#/t/home");
    expect(pageHref("c-garden")).toBe(topicHref("c-garden"));
  });
});

describe("defaultLayout", () => {
  it("places sections in catalog order", () => {
    const doc = defaultLayout(catalog);
    expect(ids(doc, "front:side")).toEqual(["weather", "prices"]);
    expect(ids(doc, "front:main")).toEqual(["brief", "timeline"]);
    expect(ids(doc, "github")).toEqual(["counts"]);
    expect(doc.areas["front:side"]?.[0]).toEqual({ section: "weather", always: false, placed: false });
    expect(doc.known).toEqual(allIds);
    expect(doc.pages.map((p) => p.id)).toEqual(BUILTIN_PAGES.map((p) => p.id));
    expect(doc.pages.every((p) => !p.custom)).toBe(true);
    expect(notShown(doc, catalog)).toEqual(["boxpet"]);
  });
});

describe("mergeLayout", () => {
  const saved = (areas: LayoutDoc["areas"], known: string[]): LayoutDoc => frozen({ pages: [], areas, known });
  const p = (section: string) => ({ section, always: false, placed: true });

  it("is the default when nothing is saved", () => {
    expect(mergeLayout(null, catalog)).toEqual(defaultLayout(catalog));
  });

  it("keeps placements it does not know", () => {
    const doc = mergeLayout(saved({ "c-later": [p("future")], "front:side": [p("other")] }, ["future", "other"]), catalog);
    expect(ids(doc, "c-later")).toEqual(["future"]);
    expect(ids(doc, "front:side")).toEqual(["other", "weather", "prices"]);
    expect(doc.known).toEqual(["future", "other", ...allIds]);
  });

  it("puts a new section after its nearest preceding default neighbour", () => {
    const cat = [meta("a", "home"), meta("b", "home"), meta("new", "home")];
    const doc = mergeLayout(saved({ home: [p("a"), p("z")] }, ["a", "b", "z"]), cat);
    expect(ids(doc, "home")).toEqual(["a", "new", "z"]);
    expect(doc.areas.home?.[1]).toEqual({ section: "new", always: false, placed: false });
  });

  it("puts a new section last when no neighbour is there", () => {
    const doc = mergeLayout(saved({ "front:side": [p("x")] }, allIds.filter((id) => id !== "prices")), catalog);
    expect(ids(doc, "front:side")).toEqual(["x", "prices"]);
  });

  it("leaves a known section without a placement not shown", () => {
    const doc = mergeLayout(saved({}, allIds), catalog);
    expect(notShown(doc, catalog)).toEqual(allIds);
  });

  it("does not add a second copy of a section that is already placed", () => {
    const doc = mergeLayout(saved({ me: [p("weather")] }, []), catalog);
    expect(ids(doc, "me")).toEqual(["weather"]);
    expect(ids(doc, "front:side")).toEqual(["prices"]);
  });

  it("appends new built-in pages and keeps the saved ones", () => {
    const mine = { id: "c-x", label: "X", button: true, custom: true };
    const home = { id: "home", label: "Start", button: false, custom: false };
    const doc = mergeLayout(frozen({ pages: [mine, home], areas: {}, known: [] }), catalog);
    expect(doc.pages.slice(0, 2)).toEqual([mine, home]);
    expect(doc.pages.length).toBe(BUILTIN_PAGES.length + 1);
    expect(doc.pages.filter((page) => page.id === "home")).toHaveLength(1);
  });
});

describe("moveSection", () => {
  it("removes the source, marks the placement as placed and keeps always", () => {
    const start = frozen(setAlways(base(), "front:side", "weather", true));
    const doc = moveSection(start, "weather", "front:side", "github", 0);
    expect(ids(doc, "front:side")).toEqual(["prices"]);
    expect(doc.areas.github?.[0]).toEqual({ section: "weather", always: true, placed: true });
  });

  it("clamps the index", () => {
    expect(ids(moveSection(base(), "weather", "front:side", "front:main", 99), "front:main")).toEqual(["brief", "timeline", "weather"]);
    expect(ids(moveSection(base(), "weather", "front:side", "front:main", -5), "front:main")).toEqual(["weather", "brief", "timeline"]);
  });

  it("moves down within one area, counting from the list without the section", () => {
    const doc = moveSection(base(), "weather", "front:side", "front:side", 1);
    expect(ids(doc, "front:side")).toEqual(["prices", "weather"]);
  });

  it("merges into a copy already in the target", () => {
    const start = frozen(setAlways(addCopy(base(), "weather", "github"), "github", "weather", true));
    const doc = moveSection(start, "weather", "front:side", "github", 0);
    expect(ids(doc, "github")).toEqual(["weather", "counts"]);
    expect(doc.areas.github?.[0]?.always).toBe(true);
    expect(ids(doc, "front:side")).toEqual(["prices"]);
  });

  it("removes only that copy when the target is null", () => {
    const start = frozen(addCopy(base(), "weather", "github"));
    const doc = moveSection(start, "weather", "front:side", null, 0);
    expect(ids(doc, "front:side")).toEqual(["prices"]);
    expect(ids(doc, "github")).toEqual(["counts", "weather"]);
  });

  it("places a section from the not shown tray", () => {
    const doc = moveSection(base(), "boxpet", null, "me", 0);
    expect(doc.areas.me).toEqual([{ section: "boxpet", always: false, placed: true }]);
  });

  it("does nothing when the section is not in the source", () => {
    const start = base();
    expect(moveSection(start, "weather", "me", "github", 0)).toBe(start);
  });
});

describe("addCopy", () => {
  it("adds one copy however often it is called", () => {
    const doc = addCopy(frozen(addCopy(base(), "weather", "me")), "weather", "me");
    expect(doc.areas.me).toEqual([{ section: "weather", always: false, placed: true }]);
    expect(ids(doc, "front:side")).toEqual(["weather", "prices"]);
  });
});

describe("addPage", () => {
  it("makes a valid id and a different one the second time", () => {
    const first = addPage(base(), "  Køkken!  ");
    expect(first.id).toBe("c-koekken");
    expect(first.doc.pages[first.doc.pages.length - 1]).toEqual({ id: "c-koekken", label: "Køkken!", button: true, custom: true });
    expect(addPage(frozen(first.doc), "Køkken!").id).toBe("c-koekken-2");
  });

  it("falls back to c-page and keeps ids and labels within their limits", () => {
    expect(addPage(base(), "日本").id).toBe("c-page");
    const long = addPage(base(), "å".repeat(60));
    expect(long.id).toMatch(/^[a-z0-9][a-z0-9:_-]{0,59}$/);
    expect(long.doc.pages[long.doc.pages.length - 1]?.label).toHaveLength(40);
  });

  it("does not take the id of an area this build does not know", () => {
    const doc = frozen({ ...defaultLayout(catalog), areas: { "c-garden": [] } });
    expect(addPage(doc, "Garden").id).toBe("c-garden-2");
  });

  it("refuses an empty label", () => {
    expect(() => addPage(base(), "   ")).toThrow();
  });
});

describe("updatePage and movePage", () => {
  it("renames and hides a page", () => {
    const doc = updatePage(base(), "me", { label: " Mine ", button: false });
    expect(doc.pages.find((p) => p.id === "me")).toEqual({ id: "me", label: "Mine", button: false, custom: false });
    expect(() => updatePage(base(), "me", { label: " " })).toThrow();
  });

  it("swaps a page with its neighbour and stops at the ends", () => {
    const start = base();
    expect(movePage(start, "me", -1).pages.slice(0, 3).map((p) => p.id)).toEqual(["home", "me", "outdoors"]);
    expect(movePage(start, "home", -1)).toBe(start);
    expect(movePage(start, "nope", 1)).toBe(start);
  });
});

describe("movePage among buttons", () => {
  it("steps over pages with the other button value, leaving them where they are", () => {
    const added = addPage(base(), "Garden");
    const start = frozen(added.doc);
    const order = start.pages.map((p) => p.id);
    const moved = movePage(start, added.id, -1).pages.map((p) => p.id);
    // Media is the nearest page with a button, a run of buttonless pages away.
    const expected = order.map((id) => (id === "media" ? added.id : id === added.id ? "media" : id));
    expect(moved).toEqual(expected);
    expect(movePage(start, "media", 1).pages.map((p) => p.id)).toEqual(expected);
  });

  it("moves a buttonless page among buttonless ones", () => {
    const moved = movePage(base(), "github", 1).pages.map((p) => p.id);
    expect(moved.indexOf("media-storage")).toBe(5);
    expect(moved.indexOf("github")).toBe(6);
  });

  it("does nothing when no page in that direction has the same button value", () => {
    const start = base();
    expect(movePage(start, "media", 1)).toBe(start);
    expect(movePage(start, "github", -1)).toBe(start);
  });
});

describe("deletePage", () => {
  it("refuses built-in pages", () => {
    const start = base();
    expect(deletePage(start, "github")).toBe(start);
  });

  it("leaves sections that were only there not shown", () => {
    const added = addPage(base(), "Garden");
    const moved = moveSection(frozen(added.doc), "counts", "github", added.id, 0);
    const copied = addCopy(frozen(moved), "weather", added.id);
    const doc = deletePage(frozen(copied), added.id);
    expect(doc.pages.some((p) => p.id === added.id)).toBe(false);
    expect(doc.areas[added.id]).toBeUndefined();
    expect(notShown(doc, catalog)).toEqual(["counts", "boxpet"]);
    expect(notShown(mergeLayout(doc, catalog), catalog)).toEqual(["counts", "boxpet"]);
  });
});

describe("resetPage", () => {
  it("resets both front areas", () => {
    let doc = moveSection(base(), "weather", "front:side", "front:main", 0);
    doc = moveSection(doc, "timeline", "front:main", "front:side", 0);
    doc = setAlways(doc, "front:side", "prices", true);
    doc = addCopy(doc, "brief", "me");
    const reset = resetPage(frozen(doc), "front", catalog);
    expect(reset.areas["front:side"]).toEqual(defaultLayout(catalog).areas["front:side"]);
    expect(reset.areas["front:main"]).toEqual(defaultLayout(catalog).areas["front:main"]);
    expect(ids(reset, "me")).toEqual(["brief"]);
  });

  it("drops sections placed by hand but keeps ones this build does not know", () => {
    const doc = frozen(addCopy(addCopy(base(), "boxpet", "github"), "future", "github"));
    const reset = resetPage(doc, "github", catalog);
    expect(ids(reset, "github")).toEqual(["counts", "future"]);
    expect(notShown(reset, catalog)).toEqual(["boxpet"]);
  });
});

describe("resetPage after a move", () => {
  it("gives the page its section back and leaves it where it was moved to", () => {
    const moved = frozen(moveSection(base(), "weather", "front:side", "github", 0));
    const reset = resetPage(moved, "front", catalog);
    expect(reset.areas["front:side"]).toEqual(defaultLayout(catalog).areas["front:side"]);
    expect(reset.areas.github).toEqual(moved.areas.github);
    expect(ids(mergeLayout(reset, catalog), "front:side")).toEqual(["weather", "prices"]);
  });

  it("drops a section that was moved in, which is then not shown", () => {
    const moved = frozen(moveSection(base(), "weather", "front:side", "github", 0));
    const reset = resetPage(moved, "github", catalog);
    expect(ids(reset, "github")).toEqual(["counts"]);
    expect(notShown(reset, catalog)).toEqual(["weather", "boxpet"]);
    expect(notShown(mergeLayout(reset, catalog), catalog)).toEqual(["weather", "boxpet"]);
  });
});

describe("known", () => {
  /** A document that has recorded nothing yet, so that whatever is known afterwards was recorded now. */
  const forgetful = () => frozen({ ...addPage(base(), "Garden").doc, known: [] });

  it("is filled with every catalog id by the operations that take the catalog", () => {
    expect(mergeLayout(forgetful(), catalog).known).toEqual(allIds);
    expect(resetPage(forgetful(), "front", catalog).known).toEqual(allIds);
  });

  it("gets the sections that an operation moves, copies or drops with a page", () => {
    expect(moveSection(forgetful(), "weather", "front:side", null, 0).known).toEqual(["weather"]);
    expect(moveSection(forgetful(), "boxpet", null, "me", 0).known).toEqual(["boxpet"]);
    expect(addCopy(forgetful(), "prices", "me").known).toEqual(["prices"]);
    const filled = frozen({ ...addCopy(forgetful(), "brief", "c-garden"), known: [] });
    expect(deletePage(filled, "c-garden").known).toEqual(["brief"]);
  });

  it("is left alone by the operations that keep every section where it is", () => {
    const start = frozen({ ...addPage(base(), "Garden").doc, known: ["weather"] });
    const results = [
      setAlways(start, "front:side", "weather", true),
      addPage(start, "Shed").doc,
      updatePage(start, "me", { button: false }),
      movePage(start, "me", 1),
    ];
    for (const doc of results) {
      expect(doc).not.toBe(start);
      expect(doc.known).toEqual(["weather"]);
    }
  });

  it("records a section it removes, so that the next merge does not bring it back", () => {
    const doc = moveSection(frozen({ ...defaultLayout(catalog), known: [] }), "weather", "front:side", null, 0);
    expect(doc.known).toContain("weather");
    expect(ids(mergeLayout(doc, catalog), "front:side")).toEqual(["prices"]);
  });
});
