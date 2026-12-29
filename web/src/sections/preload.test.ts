import { afterEach, describe, expect, it, vi } from "vitest";

import { catalog } from "./catalog";
import { defaultLayout, moveSection } from "./layout";
import { preloadFront } from "./preload";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

function spies() {
  const loaded: string[] = [];
  for (const m of catalog) {
    vi.spyOn(m, "load").mockImplementation(() => {
      loaded.push(m.id);
      return Promise.reject(new Error("offline")); // a failure here must go unnoticed
    });
  }
  return loaded;
}

describe("preloadFront", () => {
  it("starts the chunks of the front page's sections, and no others", () => {
    const loaded = spies();
    preloadFront();
    expect(loaded).toEqual(catalog.filter((m) => m.area?.startsWith("front:")).map((m) => m.id));
  });

  it("goes by the arrangement this device last saw", () => {
    const doc = moveSection(defaultLayout(catalog), "library", "front:side", "me", 0);
    localStorage.setItem("homeserver.layout", JSON.stringify(doc));
    const loaded = spies();
    preloadFront();
    expect(loaded).toContain("clock");
    expect(loaded).not.toContain("library");
  });
});
