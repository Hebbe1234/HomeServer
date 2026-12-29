import { screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { homeCatalog } from "./catalog";
import { lines, openLink, show } from "./testUtil";

const meta = homeCatalog.find((m) => m.id === "arr-shelf")!;
const NOW = new Date(2026, 11, 29, 12, 0, 0);

beforeAll(() => meta.load());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const item = (title: string, subtitle = "1995") => ({ service: "radarr", title, subtitle, at: null });
const shelf = (extra = {}) => ({
  arrived: [item("Heat"), item("Severance", "S02E01 Hello"), item("Dune"), item("Alien")],
  upcoming: [],
  downloading: 0,
  disk: { path: "/media", percent: 88.4, threshold: 85, days_left: 12 },
  as_of: "2026-12-29T10:00:00",
  stale: false,
  ...extra,
});
const trim = {
  candidates: [{ key: "a", title: "Old", service: "radarr", size_gb: 38, score: 1, reason: "unwatched" }],
  freed_gb: 0,
  as_of: "2026-12-29T10:00:00",
  stale: false,
};
const hub = (body: unknown = shelf()) => ({ "/arr": () => json(body), "/shelf-trim": () => json(trim) });

describe("shelf section", () => {
  it("mini lists arrivals and the disk", async () => {
    await show(meta, "mini", hub());
    expect(screen.getByRole("heading", { name: "Shelf" })).toBeInTheDocument();
    expect(lines()).toEqual(["New: Heat, Severance S02E01 +2 more", "Disk 88% full, 12 days left", "1 film could free 38 GB"]);
    expect(openLink()).not.toBeNull();
  });

  it.each(["medium", "full"] as const)("%s is the shelf note", async (view) => {
    await show(meta, view, hub());
    expect(screen.getByText("New on your shelf: Heat, Severance S02E01, Dune and 1 more")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Media disk /media 88% full (limit 85%), about 12 days left");
    expect(screen.getByRole("link", { name: "Disk 88 percent: 1 film could free 38 GB" })).toBeInTheDocument();
  });

  it("is not relevant when nothing landed and the disk is fine", async () => {
    await show(meta, "full", hub(shelf({ arrived: [], disk: null })));
    expect(document.querySelector('[data-slot="arr-shelf"]')).toBeNull();
    expect(meta.folds).toBe(true);
  });

  it("is urgent only with disk text", async () => {
    const module = (await meta.load()).default;
    const states: boolean[] = [];
    const spy = {
      ...meta,
      load: async () => ({
        default: {
          ...module,
          use: () => {
            const state = module.use();
            states.push(state.urgent === true);
            return state;
          },
        },
      }),
    };
    await show(spy, "full", hub(shelf({ disk: null })));
    expect(states).not.toContain(true);
    states.length = 0;
    await show({ ...spy }, "full", hub());
    expect(states).toContain(true);
  });
});
