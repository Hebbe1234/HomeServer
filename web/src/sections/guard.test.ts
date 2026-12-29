import { describe, expect, it } from "vitest";

// Everything a route draws must come from the catalog, so that the owner can move it (docs/sections.md).
// This reads the source: it walks from App.tsx and pages/ through every import except the catalog's
// lazy `load`, and holds each component found there against the list of page furniture.

const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../**/*.test.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
});

/** The components that are not sections. Add one only if it is part of the page and never a card. */
const FURNITURE = [
  // The app, its banners and what every page has.
  "App.tsx",
  "components/BreakingBanner.tsx",
  "components/ChunkBoundary.tsx",
  "components/GuestChip.tsx",
  "components/HealthNote.tsx",
  "components/HubBanner.tsx",
  "components/NoteBudget.tsx",
  "components/PapercutButton.tsx",
  "components/SourcePage.tsx",
  "components/TokenForm.tsx",
  "components/TrackedCard.tsx",
  // What draws the sections.
  "hooks/useLayout.tsx",
  "sections/Area.tsx",
  "sections/LayoutPage.tsx",
  "sections/PageData.tsx",
  "sections/PageNotice.tsx",
  "sections/SectionHost.tsx",
  // What one route puts around its sections.
  "pages/PersonPage.tsx",
  "sections/access/page.tsx",
  "sections/admin/AdminRoute.tsx",
  "sections/away/AwayRooms.tsx",
  "sections/away/words.tsx",
  "sections/backlog/messages.tsx",
  "sections/backlog/page.tsx",
  "sections/engine/EngineRoom.tsx",
  "sections/meals/MealsRoom.tsx",
  "sections/media/MediaScreen.tsx",
  "sections/media/filters.tsx",
  "sections/person/PersonNotice.tsx",
  "sections/person/subject.tsx",
  "sections/shipped/ShippedRoom.tsx",
  // The Arrange page is where sections are moved.
  "arrange/Column.tsx",
  "arrange/ItemPanel.tsx",
  "arrange/PageTools.tsx",
  "arrange/Preview.tsx",
  "pages/ArrangePage.tsx",
];

/** Where App.tsx and pages/ may take data from: a card needs data, so a new name here is suspect. */
const DATA_IN_ROUTES = [
  "App.tsx -> hooks/useAutoReload.ts",
  "App.tsx -> hooks/useAwayHeartbeat.ts",
  "App.tsx -> hooks/useBreakingNews.ts",
  "App.tsx -> hooks/useLayout.tsx",
  "App.tsx -> hooks/useServerHealth.ts",
  "App.tsx -> hooks/useTriage.ts",
  "pages/ArrangePage.tsx -> api/admin.ts",
  "pages/ArrangePage.tsx -> hooks/useLayout.tsx",
  "pages/PersonPage.tsx -> hooks/useCardEvents.ts",
];

const paths = new Map(Object.entries(sources).map(([key, text]) => [key.replace(/^\.\.\//, "").replace(/^\.\//, "sections/"), text]));

function resolve(from: string, spec: string): string | null {
  const parts = from.split("/").slice(0, -1);
  for (const part of spec.split("/")) {
    if (part === "..") parts.pop();
    else if (part !== ".") parts.push(part);
  }
  const base = parts.join("/");
  return [`${base}.tsx`, `${base}.ts`, `${base}/index.ts`, `${base}/index.tsx`, base].find((p) => paths.has(p)) ?? null;
}

function imports(path: string): string[] {
  const text = (paths.get(path) ?? "").replace(/(import|export)\s+type\s[^;]*?from\s*"[^"]*"/g, "");
  // A catalog's dynamic imports are how sections are loaded.
  const dynamic = path.endsWith("/catalog.ts") ? "" : "|\\bimport\\(\\s*";
  const pattern = new RegExp(`(?:\\bfrom\\s+|\\bimport\\s+${dynamic})"(\\.[^"]*)"`, "g");
  return [...text.matchAll(pattern)].flatMap((m) => resolve(path, m[1]!) ?? []);
}

const roots = [...paths.keys()].filter((p) => p === "App.tsx" || p.startsWith("pages/"));

function reached(): string[] {
  const seen = new Set<string>();
  const queue = [...roots];
  for (let path = queue.pop(); path !== undefined; path = queue.pop()) {
    if (seen.has(path)) continue;
    seen.add(path);
    queue.push(...imports(path));
  }
  return [...seen].sort();
}

const HOW =
  "A card must be a section in a catalog, or the owner cannot move it: see docs/sections.md. " +
  "Only page furniture (never a card) may be added to the lists in sections/guard.test.ts.";

describe("no route draws a card outside the catalog", () => {
  it("reaches the routes' own files and follows their imports", () => {
    expect(roots).toContain("pages/PersonPage.tsx");
    expect(reached()).toContain("sections/LayoutPage.tsx");
    expect(reached()).not.toContain("components/MootCard.tsx");
  });

  it("has no component on a route that is not listed as furniture", () => {
    const drawn = reached().filter((p) => p.endsWith(".tsx"));
    expect(drawn.filter((p) => !FURNITURE.includes(p)), HOW).toEqual([]);
    expect(FURNITURE.filter((p) => !drawn.includes(p)), "Take what is gone off the list.").toEqual([]);
  });

  it("has no data of its own in App.tsx or pages/", () => {
    const data = roots.flatMap((from) =>
      imports(from)
        .filter((to) => to.startsWith("hooks/") || to.startsWith("api/"))
        .map((to) => `${from} -> ${to}`),
    );
    expect(data.filter((line) => !DATA_IN_ROUTES.includes(line)), HOW).toEqual([]);
    expect(roots.filter((from) => /\bfetch\(/.test(paths.get(from)!)), HOW).toEqual([]);
  });
});
