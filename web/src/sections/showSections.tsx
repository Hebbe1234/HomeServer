// Test support: draw sections of one catalog the way a page does, inside PageData.
import type { ReactNode } from "react";

import { PageData } from "./PageData";
import { SectionHost } from "./SectionHost";
import { renderWith, settle } from "./testHub";
import type { SectionMeta, View } from "./types";

export async function showSections(
  catalog: SectionMeta[],
  ids: string[],
  { view = "full", always = false, notice = null }: { view?: View; always?: boolean; notice?: ReactNode } = {},
) {
  const metaOf = (id: string) => {
    const found = catalog.find((m) => m.id === id);
    if (!found) throw new Error(`no ${id}`);
    return found;
  };
  const result = await renderWith(
    catalog,
    <PageData needsToday={false}>
      {notice}
      {ids.map((id, i) => (
        <SectionHost key={`${id}-${i}`} meta={metaOf(id)} view={view} always={always} />
      ))}
    </PageData>,
  );
  // The first load of a section's code takes a few turns longer.
  for (let i = 0; i < 4; i++) await settle();
  return result;
}
