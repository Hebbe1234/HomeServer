import { describe, expect, it } from "vitest";

import { docOf, fake, place } from "../sections/testHub";
import { docIndex, dropIndex, edgeScroll, itemsIn, matches, columnsOf } from "./model";

const catalog = [fake("a"), fake("b"), fake("c"), fake("d")];

describe("dropIndex", () => {
  const rows = [
    { top: 0, height: 40 },
    { top: 40, height: 40 },
  ];
  it("counts the rows whose middle is above the pointer", () => {
    expect(dropIndex(rows, 5)).toBe(0);
    expect(dropIndex(rows, 25)).toBe(1);
    expect(dropIndex(rows, 65)).toBe(2);
    expect(dropIndex([], 100)).toBe(0);
  });
});

describe("docIndex", () => {
  const list = [place("a"), place("unknown"), place("b"), place("c")];

  it("gives the position after the source is removed, before the item shown there", () => {
    expect(docIndex(list, "a", ["a", "b", "c"], 0)).toBe(1); // before b
    expect(docIndex(list, "a", ["a", "b", "c"], 1)).toBe(2); // before c
    expect(docIndex(list, "c", ["a", "b", "c"], 0)).toBe(0);
  });

  it("goes to the very end past the last shown item", () => {
    expect(docIndex(list, "a", ["a", "b", "c"], 2)).toBe(3);
    expect(docIndex([], "a", [], 0)).toBe(0);
  });
});

describe("edgeScroll", () => {
  it("scrolls only near an edge, towards it", () => {
    expect(edgeScroll(200, 400, 400, 800)).toEqual({ dx: 0, dy: 0 });
    expect(edgeScroll(200, 5, 400, 800).dy).toBeLessThan(0);
    expect(edgeScroll(200, 795, 400, 800).dy).toBeGreaterThan(0);
    expect(edgeScroll(5, 400, 400, 800).dx).toBeLessThan(0);
    expect(edgeScroll(395, 400, 400, 800).dx).toBeGreaterThan(0);
  });
});

describe("columns", () => {
  const doc = docOf({ "front:main": [place("a"), place("gone"), place("a")], "c-new-build": [place("b")], home: [place("c")] });

  it("lists only known sections, once each", () => {
    expect(itemsIn(doc, "front:main", catalog).map((i) => i.meta.id)).toEqual(["a"]);
  });

  it("counts a page saved by a newer build as a column, so its sections are not under Not shown", () => {
    const withUnknown = {
      ...doc,
      pages: [...doc.pages, { id: "c-new-build", label: "Later", button: true, custom: false }],
    };
    expect(columnsOf(withUnknown).map((c) => c.label)).toContain("Later");
    expect(itemsIn(withUnknown, null, catalog).map((i) => i.meta.id)).toEqual(["d"]);
  });

  it("matches on label and id", () => {
    expect(matches(catalog[0]!, "LABEL A")).toBe(true);
    expect(matches(catalog[0]!, "a")).toBe(true);
    expect(matches(catalog[0]!, "zzz")).toBe(false);
  });
});

describe("docIndex past the last shown item", () => {
  it("stays beside it, before entries that are out of sight", () => {
    const list = [place("a"), place("b"), place("c")];
    expect(docIndex(list, "x", ["b"], 1)).toBe(2);
  });
});
