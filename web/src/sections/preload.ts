import { deviceLayout, placementsIn } from "../hooks/useLayout";
import { catalog } from "./catalog";

/** Starts fetching the front page's chunks before the page is drawn, so they do not queue behind it. */
export function preloadFront(): void {
  const doc = deviceLayout(catalog);
  for (const area of ["front:side", "front:main"]) {
    for (const placement of placementsIn(doc, area)) {
      // A failure shows up, and is retried, where the section is drawn.
      catalog.find((m) => m.id === placement.section)?.load().catch(() => {});
    }
  }
}
